"""Automated tests for Phase 4: dashboard, Chart.js analytics, scan history management,
scan details, recommended safety actions and duplicate-request protection.

Run:  python -m unittest discover -s tests -v

Uses FakeClassifier (from test_app.py) so the tests are fast and work offline.
"""
import json
import os
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_app import Base, MSG_FRAUD, MSG_OK, MSG_SPAM, URL_OK, URL_PHISH

import content_analyzer
from services import guidance


class Phase4Base(Base):
    def insert_scan(self, scan_type="message", verdict="safe", summary="seed scan", input_text="seed input",
                    confidence=0.9, model_prediction="legitimate", created_at=None, details=None, is_demo=0):
        today = datetime.now(timezone.utc).date()
        con = sqlite3.connect(self.app.config["DATABASE"])
        con.execute(
            "INSERT INTO scans (scan_type, input_text, verdict, summary, details_json, is_demo, created_at,"
            " confidence, model_prediction, model_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (scan_type, input_text, verdict, summary, json.dumps(details or {}), is_demo,
             created_at or f"{today.isoformat()}T09:00:00+00:00", confidence, model_prediction, "test/model"),
        )
        con.commit()
        last = con.execute("SELECT id FROM scans ORDER BY id DESC LIMIT 1").fetchone()[0]
        con.close()
        return last

    def scan_message(self, text="Hello, a normal note for you", probs=None, **extra):
        self.inject("message", probs or MSG_OK)
        payload = {"text": text}
        payload.update(extra)
        return self.post_json("/api/scan/message", payload)

    def scan_url(self, url="https://example.org/page", probs=None, **extra):
        self.inject("url", probs or URL_OK)
        payload = {"url": url}
        payload.update(extra)
        return self.post_json("/api/scan/url", payload)


# ---------------------------------------------------------------------------
# Dashboard: real database statistics, Chart.js hooks, live refresh markup
# ---------------------------------------------------------------------------
class DashboardTests(Phase4Base):
    def test_dashboard_has_eight_stat_cards_and_three_chartjs_canvases(self):
        html = self.client.get("/").get_data(as_text=True)
        for needle in ("Total Scans", "Likely Safe Scans", "Suspicious Scans", "Potential Scam Scans",
                       "Message Scans", "URL Scans", "Screenshot Scans", "QR Code Scans",
                       'id="stat-total"', 'id="stat-safe"', 'id="stat-suspicious"', 'id="stat-scam"',
                       'id="stat-message"', 'id="stat-url"', 'id="stat-screenshot"', 'id="stat-qr"',
                       "Detection Result Distribution", "Scan Type Distribution", "Daily Scanning Activity",
                       'id="chart-results"', 'id="chart-types"', 'id="chart-daily"',
                       'id="dashboard-data"', "js/vendor/chart.umd.js", "Phase 5"):
            self.assertIn(needle, html, needle)
        # Chart.js must be loaded locally (CSP allows only same-origin scripts) and before main.js.
        self.assertLess(html.index("js/vendor/chart.umd.js"), html.index("js/main.js"))

    def test_chartjs_vendor_file_is_served_locally(self):
        r = self.client.get("/static/js/vendor/chart.umd.js")
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertGreater(len(body), 50000)
        self.assertIn("Chart.js", body[:2000])

    def test_stats_are_computed_from_actual_database_rows(self):
        empty = self.client.get("/api/stats")
        self.assertEqual(empty.headers.get("Cache-Control"), "no-store")
        d = empty.get_json()
        self.assertEqual((d["total"], d["safe"], d["suspicious"], d["scam"], d["not_analyzed"]), (0, 0, 0, 0, 0))
        self.assertEqual(d["by_type"], {"message": 0, "url": 0, "screenshot": 0, "qr": 0})
        self.assertEqual(len(d["last_7_days"]), 7)

        self.scan_message()                                       # message, safe
        self.scan_message("URGENT: share your OTP now", MSG_FRAUD)  # message, scam
        self.scan_url("https://bad.example.org", URL_PHISH)       # url, scam
        today = datetime.now(timezone.utc).date()
        yesterday = (today - timedelta(days=1)).isoformat()
        self.insert_scan("screenshot", "suspicious", created_at=f"{yesterday}T08:00:00+00:00")
        self.insert_scan("qr", "not_analyzed")

        s = self.client.get("/api/stats").get_json()
        self.assertEqual(s["total"], 5)
        self.assertEqual((s["safe"], s["suspicious"], s["scam"], s["not_analyzed"]), (1, 1, 2, 1))
        self.assertEqual(s["by_type"], {"message": 2, "url": 1, "screenshot": 1, "qr": 1})
        daily = {d["date"]: d["count"] for d in s["last_7_days"]}
        self.assertEqual(daily[today.isoformat()], 4)       # the 4 scans saved just now
        self.assertEqual(daily[yesterday], 1)               # the older screenshot scan

        html = self.client.get("/").get_data(as_text=True)
        for needle in ('id="stat-total">5<', 'id="stat-safe">1<', 'id="stat-suspicious">1<',
                       'id="stat-scam">2<', 'id="stat-message">2<', 'id="stat-url">1<',
                       'id="stat-screenshot">1<', 'id="stat-qr">1<', 'id="stat-not-analyzed">1<'):
            self.assertIn(needle, html, needle)

    def test_dashboard_stats_update_when_a_new_scan_is_saved(self):
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 0)
        r = self.scan_message()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["result"]["verdict"], "safe")
        s = self.client.get("/api/stats").get_json()
        self.assertEqual((s["total"], s["safe"], s["by_type"]["message"]), (1, 1, 1))
        self.scan_url("https://bad.example.org", URL_PHISH)
        s = self.client.get("/api/stats").get_json()
        self.assertEqual((s["total"], s["scam"], s["by_type"]["url"]), (2, 1, 1))
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="stat-total">2<', html)
        self.assertIn('id="stat-url">1<', html)

    def test_frontend_supports_live_refresh_and_uses_chartjs(self):
        js = self.client.get("/static/js/main.js").get_data(as_text=True)
        for needle in ("initDashboard", "chart-results", "chart-types", "chart-daily", "/api/stats",
                       "setInterval", "visibilitychange", "scamshield:last-scan", "new window.Chart"):
            self.assertIn(needle, js, needle)
        self.assertNotIn("drawDonut", js)          # old inline SVG charts were replaced
        css = self.client.get("/static/css/style.css").get_data(as_text=True)
        for needle in (".chart-canvas", ".action-box", ".row-actions", ".filter-search", ".stat-link"):
            self.assertIn(needle, css, needle)


# ---------------------------------------------------------------------------
# History: search, filters, pagination
# ---------------------------------------------------------------------------
class HistorySearchFilterTests(Phase4Base):
    def seed_four(self):
        self.url_id = self.insert_scan("url", "scam", "login-bank.example.com", "login-bank.example.com",
                                       confidence=0.88, model_prediction="phishing")
        self.msg_id = self.insert_scan("message", "suspicious", "Message (18 characters, Hindi)",
                                       "Message (18 characters, Hindi)", confidence=0.70, model_prediction="spam")
        self.shot_id = self.insert_scan("screenshot", "safe", "Screenshot OCR text (40 characters, English)",
                                        "Screenshot OCR text (40 characters, English)", confidence=0.95,
                                        model_prediction="legitimate")
        self.qr_id = self.insert_scan("qr", "not_analyzed", "QR image (PNG, 200x200) - no readable QR code",
                                      "QR image (PNG, 200x200) - no readable QR code", confidence=None,
                                      model_prediction=None)
        return [self.url_id, self.msg_id, self.shot_id, self.qr_id]

    def test_history_page_lists_required_columns_and_controls(self):
        ids = self.seed_four()
        html = self.client.get("/history").get_data(as_text=True)
        for needle in ("Scan ID", "Scan type", "Detection result", "Confidence score", "Date and time",
                       "Actions", 'id="f-search"', 'name="q"', 'id="f-type"', 'id="f-verdict"',
                       "delete-scan-form", 'id="clear-history-form"', "Clear all history"):
            self.assertIn(needle, html, needle)
        for scan_id in ids:
            self.assertIn(f'#{scan_id}', html)
            self.assertIn(f'/history/{scan_id}"', html)     # details link
            self.assertIn(f'/history/{scan_id}/delete', html)  # delete form
        self.assertIn("88.0%", html)
        self.assertIn("phishing", html)

    def test_search_by_domain_id_model_and_type(self):
        ids = self.seed_four()
        by_domain = self.client.get("/history", query_string={"q": "login-bank"}).get_data(as_text=True)
        self.assertIn("login-bank.example.com", by_domain)
        self.assertNotIn("Message (18 characters", by_domain)
        self.assertNotIn("no readable QR code", by_domain)

        by_id = self.client.get("/history", query_string={"q": f"#{ids[1]}"}).get_data(as_text=True)
        self.assertIn(f"#{ids[1]}", by_id)
        self.assertNotIn(f"#{ids[0]}", by_id)

        by_model = self.client.get("/history", query_string={"q": "phishing"}).get_data(as_text=True)
        self.assertIn("login-bank.example.com", by_model)
        self.assertNotIn("Screenshot OCR text", by_model)

        by_type = self.client.get("/history", query_string={"q": "screenshot"}).get_data(as_text=True)
        self.assertIn("Screenshot OCR text", by_type)
        self.assertNotIn("login-bank.example.com", by_type)

        by_verdict = self.client.get("/history", query_string={"q": "not_analyzed"}).get_data(as_text=True)
        self.assertIn("no readable QR code", by_verdict)
        self.assertNotIn("login-bank.example.com", by_verdict)

    def test_search_wildcards_are_matched_literally(self):
        self.seed_four()
        # "%" is not treated as a wildcard, so it matches nothing (a plain LIKE '%' would return every row).
        for term in ("%", "%%", "log%n", "login%bank"):
            html = self.client.get("/history", query_string={"q": term}).get_data(as_text=True)
            self.assertIn("No scans found", html, term)
        # "_" is matched literally too: only the stored "not_analyzed" verdict contains an underscore.
        under = self.client.get("/history", query_string={"q": "_"}).get_data(as_text=True)
        self.assertIn("no readable QR code", under)
        self.assertNotIn("login-bank.example.com", under)
        self.assertNotIn("Screenshot OCR text", under)

    def test_filter_by_type_verdict_and_combined_search(self):
        self.seed_four()
        url_only = self.client.get("/history", query_string={"type": "url"}).get_data(as_text=True)
        self.assertIn("login-bank.example.com", url_only)
        self.assertNotIn("Screenshot OCR text", url_only)
        self.assertNotIn("no readable QR code", url_only)

        scam_only = self.client.get("/history", query_string={"verdict": "scam"}).get_data(as_text=True)
        self.assertIn("login-bank.example.com", scam_only)
        self.assertNotIn("Message (18 characters", scam_only)

        combined = self.client.get("/history", query_string={"type": "url", "verdict": "safe"}).get_data(as_text=True)
        self.assertIn("No scans found", combined)
        combined_ok = self.client.get("/history", query_string={"type": "url", "verdict": "scam", "q": "bank"})
        self.assertIn("login-bank.example.com", combined_ok.get_data(as_text=True))

    def test_pagination_keeps_search_and_filters(self):
        for _ in range(12):
            self.insert_scan("url", "safe", "fold.example.org", "fold.example.org")
        self.insert_scan("message", "safe", "other", "other")
        page1 = self.client.get("/history", query_string={"type": "url", "q": "fold"}).get_data(as_text=True)
        self.assertIn("page 1 of 2", page1)
        self.assertIn("fold.example.org", page1)
        self.assertNotIn(">other<", page1)
        self.assertIn("q=fold", page1)
        self.assertIn("type=url", page1)
        page2_html = self.client.get("/history", query_string={"type": "url", "q": "fold", "page": 2}).get_data(as_text=True)
        self.assertIn("page 2 of 2", page2_html)
        self.assertIn("fold.example.org", page2_html)
        self.assertIn("Previous", page2_html)
        self.assertNotIn("Next", page2_html)


# ---------------------------------------------------------------------------
# Scan details page
# ---------------------------------------------------------------------------
class ScanDetailTests(Phase4Base):
    def test_message_scan_detail_shows_model_output_rules_and_action_separately(self):
        secret = "864209"
        r = self.scan_message(f"URGENT: Your OTP is {secret}. Verify at https://login.example.org/verify?token=SECRETTOKEN",
                              MSG_FRAUD)
        scan_id = r.get_json()["scan_id"]
        d = self.client.get(f"/history/{scan_id}")
        self.assertEqual(d.status_code, 200)
        html = d.get_data(as_text=True)
        for needle in (f"Scan #{scan_id}", "Potential Scam", "AI MODEL RESULT", "Original AI model prediction",
                       "fraud", "91.0%", "Confidence score", "Important suspicious indicators",
                       "common scam phrase", "not by the AI model", "classified this message as",
                       "Recommended safety action", "Do not reply", "not produced by the AI model",
                       "Scan type", "Message", "Date and time"):
            self.assertIn(needle, html, needle)
        # the message text and the link are never stored, so they cannot appear on the details page
        self.assertNotIn(secret, html)
        self.assertNotIn("SECRETTOKEN", html)
        self.assertNotIn("login.example.org", html)

    def test_url_scan_detail_never_claims_the_link_was_opened(self):
        r = self.scan_url("https://login-bank.example.org/reset?token=SECRETTOKEN123", URL_PHISH)
        scan_id = r.get_json()["scan_id"]
        html = self.client.get(f"/history/{scan_id}").get_data(as_text=True)
        for needle in ("login-bank.example.org", "No - never opened", "phishing", "88.0%",
                       "Do not open this link", "not by the AI model"):
            self.assertIn(needle, html, needle)
        self.assertNotIn("SECRETTOKEN123", html)
        self.assertNotIn("/reset", html)

    def test_detail_page_renders_separate_analyses_ocr_and_qr_summaries(self):
        details = {
            "verdict": "scam", "label": "Potential Scam", "model_prediction": "phishing",
            "model_id": "url-model", "confidence": 0.88,
            "probabilities": {"legitimate": 0.12, "phishing": 0.88}, "language": "English", "url_opened": False,
            "explanation": "The model classified this URL as phishing with 88.0% confidence.",
            "indicators": ["Does not use HTTPS (connection is not encrypted)"],
            "indicators_note": "Found by simple URL-shape checks, not by the AI model.",
            "recommended_action": "Treat this screenshot as a potential scam.",
            "recommended_steps": ["Step one.", "Step two."],
            "guidance_note": guidance.GUIDANCE_NOTE,
            "analyses": [
                {"content_type": "text", "analyzed": True, "verdict": "suspicious", "label": "Suspicious",
                 "model_prediction": "spam", "model_id": "msg-model", "confidence": 0.7,
                 "probabilities": {"fraud": 0.1, "spam": 0.7, "legitimate": 0.2}, "language": "English"},
                {"content_type": "url", "analyzed": True, "verdict": "scam", "label": "Potential Scam",
                 "model_prediction": "phishing", "model_id": "url-model", "confidence": 0.88,
                 "probabilities": {"legitimate": 0.12, "phishing": 0.88},
                 "domain": "login.example.org", "url_opened": False},
            ],
            "ocr": {"engine_used": "tesseract", "languages_used": ["eng", "hin"], "languages_missing": []},
            "qr": {"found": True, "count": 2, "backends_used": ["opencv", "pyzbar"]},
            "notes": ["Two QR codes were found."],
        }
        scan_id = self.insert_scan("screenshot", "scam", "Screenshot OCR text (200 characters, English)",
                                   "Screenshot OCR text (200 characters, English)", confidence=0.88,
                                   model_prediction="phishing", details=details)
        html = self.client.get(f"/history/{scan_id}").get_data(as_text=True)
        for needle in ("Separate analyses (2)", "LINK", "TEXT", "login.example.org", "No - never opened",
                       "tesseract", "eng, hin", "QR codes detected", "opencv, pyzbar",
                       "Two QR codes were found.", "Recommended safety action", "Step one.", "Step two.",
                       "Stored model probabilities", "Does not use HTTPS"):
            self.assertIn(needle, html, needle)
        self.assertIn("Screenshot", html)

    def test_unknown_scan_returns_404_and_old_rows_do_not_crash(self):
        self.assertEqual(self.client.get("/history/99999").status_code, 404)
        con = sqlite3.connect(self.app.config["DATABASE"])
        con.execute(
            "INSERT INTO scans (scan_type, input_text, verdict, summary, details_json, is_demo, created_at)"
            " VALUES ('url', 'old.example.org', 'scam', 'old row', 'not-json', 1, '2026-12-18T10:00:00+00:00')")
        con.commit()
        old_id = con.execute("SELECT id FROM scans ORDER BY id DESC LIMIT 1").fetchone()[0]
        con.close()
        r = self.client.get(f"/history/{old_id}")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("old.example.org", html)
        self.assertIn("DEMO RESULT", html)
        self.assertIn("Recommended safety action", html)      # guidance computed from the stored verdict
        self.assertIn("Do not open this link", html)

    def test_scan_detail_escapes_html(self):
        scan_id = self.insert_scan("url", "scam", "<script>alert('x')</script>", "<b>bold</b>")
        html = self.client.get(f"/history/{scan_id}").get_data(as_text=True)
        self.assertNotIn("<script>alert('x')</script>", html)
        self.assertNotIn("<b>bold</b>", html)
        self.assertIn("&lt;script&gt;", html)


# ---------------------------------------------------------------------------
# History delete + clear
# ---------------------------------------------------------------------------
class HistoryDeleteTests(Phase4Base):
    def test_delete_requires_csrf(self):
        scan_id = self.insert_scan()
        r = self.client.post(f"/history/{scan_id}/delete")
        self.assertEqual(r.status_code, 302)               # bounced to the dashboard with an error flash
        self.assertEqual(len(self.raw_rows()), 1)

    def test_delete_single_scan_removes_only_that_row(self):
        keep_id = self.insert_scan("message", "safe", "keep me", "keep me")
        drop_id = self.insert_scan("url", "scam", "drop.example.org", "drop.example.org")
        r = self.client.post(f"/history/{drop_id}/delete",
                             data={"csrf_token": self.token, "next": "/history?type=url"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("/history?type=url", r.headers["Location"])
        rows = self.raw_rows()
        self.assertEqual([row["id"] for row in rows], [keep_id])
        page = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn(f"Scan #{drop_id} was deleted", page)

    def test_delete_unknown_scan_reports_friendly_error(self):
        r = self.client.post("/history/99999/delete", data={"csrf_token": self.token}, follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("was not found", r.get_data(as_text=True))

    def test_delete_next_parameter_cannot_redirect_to_another_site(self):
        scan_id = self.insert_scan()
        for bad_next in ("//evil.example/phish", "https://evil.example", "/history\\evil", "/about"):
            r = self.client.post(f"/history/{scan_id}/delete",
                                 data={"csrf_token": self.token, "next": bad_next})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.headers["Location"], "/history", bad_next)
            if self.raw_rows() == []:
                scan_id = self.insert_scan()

    def test_clear_all_deletes_every_row(self):
        self.insert_scan()
        self.insert_scan("url")
        r = self.client.post("/history/clear", data={"csrf_token": self.token}, follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Scan history cleared", r.get_data(as_text=True))
        self.assertEqual(self.raw_rows(), [])


# ---------------------------------------------------------------------------
# Recommended safety action (fixed guidance, separate from the AI model)
# ---------------------------------------------------------------------------
class RecommendedActionTests(Phase4Base):
    def test_message_results_include_guidance_and_keep_model_output_separate(self):
        seen_actions = {}
        for probs, prediction, verdict in ((MSG_FRAUD, "fraud", "scam"), (MSG_SPAM, "spam", "suspicious"),
                                           (MSG_OK, "legitimate", "safe")):
            r = self.scan_message("Sample message text here", probs).get_json()["result"]
            self.assertEqual((r["model_prediction"], r["verdict"]), (prediction, verdict))
            self.assertTrue(isinstance(r["recommended_action"], str) and r["recommended_action"])
            self.assertTrue(isinstance(r["recommended_steps"], list) and r["recommended_steps"])
            self.assertTrue(all(isinstance(s, str) and s for s in r["recommended_steps"]))
            self.assertIn("not produced by the AI model", r["guidance_note"])
            self.assertIn("not by the AI model", r["indicators_note"])   # rule-based indicators stay separate
            seen_actions[verdict] = r["recommended_action"]
        self.assertEqual(len(set(seen_actions.values())), 3)
        self.assertIn("Do not reply", seen_actions["scam"])
        self.assertIn("Be careful", seen_actions["suspicious"])
        self.assertIn("No strong scam signals", seen_actions["safe"])

    def test_url_results_recommend_actions_by_verdict(self):
        scam = self.scan_url("https://bad.example.org/page", URL_PHISH).get_json()["result"]
        self.assertIn("Do not open this link", scam["recommended_action"])
        self.assertIn("Do not open this link", scam["recommended_steps"][0] + scam["recommended_action"])
        safe = self.scan_url("https://example.org/page", URL_OK).get_json()["result"]
        self.assertIn("looks likely safe", safe["recommended_action"])
        self.assertIn("not produced by the AI model", safe["guidance_note"])
        self.assertNotEqual(scam["recommended_action"], safe["recommended_action"])

    def test_screenshot_and_qr_guidance_follow_the_scan_kind(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_PHISH)
        analyses = [content_analyzer.analyze_text_content("URGENT: share your OTP now")]
        shot = content_analyzer.aggregate(analyses, notice="n", scan_kind="screenshot")
        self.assertEqual(shot["verdict"], "scam")
        self.assertIn("screenshot", shot["recommended_action"])
        qr = content_analyzer.aggregate(analyses, notice="n", scan_kind="qr")
        self.assertIn("QR code", qr["recommended_action"])
        self.assertIn("not produced by the AI model", qr["guidance_note"])
        none = content_analyzer.not_analysed_result("No readable QR code found", ["none found"], scan_kind="qr")
        self.assertEqual(none["verdict"], "not_analyzed")
        self.assertIn("No readable QR code was found", none["recommended_action"])
        self.assertTrue(none["recommended_steps"])

    def test_screenshot_reviewed_text_api_returns_and_stores_guidance(self):
        self.inject("message", MSG_FRAUD)
        r = self.post_json("/api/scan/screenshot", {"text": "URGENT: Your bank account will be blocked, share OTP 864209 now"})
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["result"]["verdict"], "scam")
        self.assertIn("Treat this screenshot as a potential scam", d["result"]["recommended_action"])
        row = [x for x in self.raw_rows() if x["id"] == d["scan_id"]][0]
        stored = json.loads(row["details_json"])
        self.assertEqual(stored["recommended_action"], d["result"]["recommended_action"])
        self.assertEqual(stored["recommended_steps"], d["result"]["recommended_steps"])
        html = self.client.get(f"/history/{d['scan_id']}").get_data(as_text=True)
        self.assertIn("Treat this screenshot as a potential scam", html)
        self.assertIn("Recommended safety action", html)
        self.assertNotIn("864209", row["details_json"])   # OCR/message text is never stored
        self.assertNotIn("864209", html)

    def test_screenshot_reviewed_text_saves_whitelisted_ocr_metadata(self):
        self.inject("message", MSG_OK)
        r = self.post_json("/api/scan/screenshot", {
            "text": "Hello, this is a normal note for you.",
            "ocr": {"engine_used": "tesseract", "languages_used": ["eng", "hin"], "languages_missing": [],
                    "secret": "do-not-store", "notes": ["x" * 500]},
        })
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        expected = {"engine_used": "tesseract", "languages_used": ["eng", "hin"], "languages_missing": []}
        self.assertEqual(d["result"]["ocr"], expected)
        row = [x for x in self.raw_rows() if x["id"] == d["scan_id"]][0]
        stored = json.loads(row["details_json"])
        self.assertEqual(stored["ocr"], expected)          # only the whitelisted metadata is kept
        self.assertNotIn("do-not-store", row["details_json"])
        html = self.client.get(f"/history/{d['scan_id']}").get_data(as_text=True)
        for needle in ("OCR engine", "tesseract", "eng, hin"):
            self.assertIn(needle, html, needle)

    def test_screenshot_reviewed_text_ignores_invalid_ocr_metadata(self):
        self.inject("message", MSG_OK)
        for bad in ("text", 5, {"engine_used": ["x"], "languages_used": "eng"}, {"engine_used": "   "}):
            r = self.post_json("/api/scan/screenshot", {"text": "A normal message for you", "ocr": bad})
            self.assertEqual(r.status_code, 200, bad)
            self.assertIsNone(r.get_json()["result"].get("ocr"), bad)

    def test_guidance_module_is_fixed_text(self):
        g = guidance.guidance("scam", "qr")
        self.assertEqual(set(g), {"recommended_action", "recommended_steps", "guidance_note"})
        self.assertIn("QR code", g["recommended_action"])
        self.assertEqual(guidance.guidance("unknown-verdict", "unknown-kind"),
                         guidance.guidance("not_analyzed", "message"))
        self.assertIn("not produced by the AI model", guidance.GUIDANCE_NOTE)
        self.assertEqual(guidance.recommended_action("safe", "message"),
                         guidance.guidance("safe", "message")["recommended_action"])

    def test_minimal_storage_keeps_guidance_and_explanation_but_no_content(self):
        self.inject("message", MSG_FRAUD)
        analyses = [content_analyzer.analyze_text_content("URGENT: Your OTP is 864209, share it now")]
        result = content_analyzer.aggregate(analyses, extracted_text="URGENT: Your OTP is 864209, share it now",
                                            notice="n", scan_kind="screenshot")
        stored = content_analyzer.minimal_storage(result)
        blob = json.dumps(stored)
        for key in ("recommended_action", "recommended_steps", "guidance_note", "explanation",
                    "indicators", "indicators_note"):
            self.assertIn(key, stored, key)
        self.assertNotIn("864209", blob)
        self.assertNotIn("extracted_text", stored)
        self.assertNotIn('"content"', blob)


# ---------------------------------------------------------------------------
# Duplicate-request protection (request_id idempotency)
# ---------------------------------------------------------------------------
class IdempotencyTests(Phase4Base):
    def test_repeated_request_id_saves_only_one_row(self):
        self.inject("message", MSG_OK)
        first = self.post_json("/api/scan/message", {"text": "A perfectly normal message", "request_id": "req-dup-0001"})
        second = self.post_json("/api/scan/message", {"text": "A perfectly normal message", "request_id": "req-dup-0001"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.get_json()["scan_id"], second.get_json()["scan_id"])
        self.assertEqual(second.get_json()["result"]["verdict"], "safe")
        self.assertEqual(len(self.raw_rows()), 1)
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 1)
        third = self.post_json("/api/scan/message", {"text": "A perfectly normal message", "request_id": "req-dup-0002"})
        self.assertNotEqual(first.get_json()["scan_id"], third.get_json()["scan_id"])
        self.assertEqual(len(self.raw_rows()), 2)

    def test_repeated_request_id_for_url_and_screenshot_text(self):
        self.inject("url", URL_PHISH)
        for _ in range(2):
            r = self.post_json("/api/scan/url", {"url": "https://bad.example.org/x", "request_id": "req-url-0001"})
            self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.raw_rows()), 1)
        self.inject("message", MSG_SPAM)
        ids = []
        for _ in range(2):
            r = self.post_json("/api/scan/screenshot", {"text": "Your parcel is on hold, pay a small fee",
                                                         "request_id": "req-shot-0001"})
            ids.append(r.get_json()["scan_id"])
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(self.raw_rows()), 2)        # one url row + one screenshot row

    def test_request_id_is_scoped_per_type_and_invalid_ids_are_ignored(self):
        self.scan_message(request_id="req-shared-01")
        self.scan_url(request_id="req-shared-01")
        self.assertEqual(len(self.raw_rows()), 2)        # same id on a different scan type is a separate scan
        self.scan_message(request_id="x" * 200)          # too long -> ignored, saved normally
        self.scan_message(request_id={"bad": "shape"})   # wrong type -> ignored, saved normally
        self.scan_message(request_id="bad id!")          # bad characters -> ignored, saved normally
        self.assertEqual(len(self.raw_rows()), 5)


if __name__ == "__main__":
    unittest.main()
