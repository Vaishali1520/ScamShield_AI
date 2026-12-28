"""Automated tests for Phase 5: final security review, input hardening, database safety,
performance helpers and the four scanning workflows.

Run with:   pytest tests/test_phase5.py -v
(or:         python -m unittest tests.test_phase5 -v)

All tests here are FAST and OFFLINE:
  * AI model inference is replaced by FakeClassifier (defined in test_app.py).
  * OCR and QR decoding are mocked in tests that only need their output shape.
Real model, OCR and QR inference is covered by tests/test_live_models.py and
tests/test_live_phase3.py (run with SCAMSHIELD_RUN_LIVE_TESTS=1).
"""
import io
import json
import os
import re
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image
from werkzeug.datastructures import FileStorage

import database
import model_loader
import qr_detector
from services.validators import ValidationError, validate_image
from test_app import Base, MSG_FRAUD, MSG_OK, MSG_SPAM, URL_OK, URL_PHISH, png_bytes


def png_with_size(width, height):
    buf = io.BytesIO()
    Image.new("1", (width, height), 1).save(buf, "PNG")
    return buf.getvalue()


def multipart(client, path, headers, filename="sample.png", payload=None, extra=None):
    data = {"image": (io.BytesIO(png_bytes() if payload is None else payload), filename)}
    data.update(extra or {})
    return client.post(path, data=data, headers=headers, content_type="multipart/form-data")


class SecurityHeaderTests(Base):
    def test_security_headers_on_pages_and_api(self):
        for path in ("/", "/history", "/api/stats", "/api/models/status", "/static/js/main.js"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff", path)
            self.assertEqual(r.headers.get("X-Frame-Options"), "DENY", path)
            self.assertEqual(r.headers.get("Referrer-Policy"), "same-origin", path)
            self.assertIn("camera=()", r.headers.get("Permissions-Policy", ""), path)
            csp = r.headers.get("Content-Security-Policy", "")
            self.assertIn("default-src 'self'", csp, path)
            self.assertIn("script-src 'self'", csp, path)
            self.assertNotIn("unsafe-inline", csp, path)
            r.close()
        api = self.client.get("/api/stats")
        self.assertEqual(api.headers.get("Cache-Control"), "no-store")
        api.close()

    def test_session_cookie_is_httponly_and_samesite_lax(self):
        fresh = self.app.test_client()                 # new session: the page creates the CSRF token
        r = fresh.get("/")
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("session=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        r.close()
        self.assertTrue(self.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(self.app.config["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertFalse(self.app.config["SESSION_COOKIE_SECURE"])   # local HTTP default

    def test_pages_use_no_inline_script_or_inline_event_handlers(self):
        for path in ("/", "/message", "/url", "/screenshot", "/qr", "/history", "/about", "/does-not-exist"):
            r = self.client.get(path)
            html = r.get_data(as_text=True)
            r.close()
            self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), path)
            self.assertNotIn("onclick=", html, path)
            self.assertNotIn("onerror=", html, path)
            self.assertNotIn("javascript:", html, path)

    def test_error_responses_do_not_leak_internals(self):
        r = self.client.get("/api/does-not-exist")
        self.assertEqual(r.status_code, 404)
        body = r.get_data(as_text=True)
        self.assertEqual(json.loads(body)["ok"], False)
        for secret in ("Traceback", "sqlite3", "site-packages", "File \""):
            self.assertNotIn(secret, body)

        r = self.client.get("/no-such-page")
        self.assertEqual(r.status_code, 404)
        html = r.get_data(as_text=True)
        self.assertNotIn("Traceback", html)
        self.assertIn("does not exist", html)

        r = self.client.get("/api/scan/message")             # wrong method on an API route
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.get_json()["ok"], False)
        self.assertIn("Method not allowed", r.get_json()["error"])

        r = self.client.get("/history/clear")                # wrong method on a page route
        self.assertEqual(r.status_code, 405)
        self.assertIn("not allowed", r.get_data(as_text=True))

    def test_history_filter_values_are_validated_not_echoed(self):
        self.inject("message", MSG_OK)
        self.post_json("/api/scan/message", {"text": "A perfectly normal message"})
        marker_a, marker_b = "zz-bad-type", "zz-bad-verdict"
        html = self.client.get("/history", query_string={"type": marker_a, "verdict": marker_b}).get_data(as_text=True)
        self.assertEqual(html.count("No scans found"), 0)
        self.assertIn("Message (26 characters, English)", html)
        self.assertNotIn(marker_a, html)
        self.assertNotIn(marker_b, html)
        for bad in ("<script>alert(1)</script>", "message' OR '1'='1"):
            page = self.client.get("/history", query_string={"type": bad, "verdict": bad}).get_data(as_text=True)
            self.assertNotIn("<script>alert(1)</script>", page)
            self.assertNotIn(bad, page)

    def test_csrf_is_enforced_for_json_and_form_endpoints(self):
        self.inject("message", MSG_OK)
        self.inject("url", URL_PHISH)
        r = self.post_json("/api/scan/message", {"text": "A perfectly normal message"}, headers={})
        self.assertEqual(r.status_code, 400)
        r = self.post_json("/api/scan/message", {"text": "A perfectly normal message"},
                           headers={"X-CSRF-Token": "wrong-token"})
        self.assertEqual(r.status_code, 400)
        scan_id = self._seed_row()
        r = self.client.post(f"/history/{scan_id}/delete", data={"next": "/history"})
        self.assertEqual(r.status_code, 302)                  # bounced with error flash, nothing deleted
        self.assertEqual(len(self.raw_rows()), 1)
        r = self.client.post("/history/clear", data={"csrf_token": "wrong"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(self.raw_rows()), 1)

    def test_delete_next_parameter_only_allows_the_history_page(self):
        for bad_next in ("//evil.example/phish", "https://evil.example", "/history\\evil",
                         "/history/5", "/history-evil", "/about", "/history\r\nX-Injected: 1"):
            scan_id = self._seed_row()
            r = self.client.post(f"/history/{scan_id}/delete",
                                 data={"csrf_token": self.token, "next": bad_next})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.headers["Location"], "/history", bad_next)
        scan_id = self._seed_row()
        r = self.client.post(f"/history/{scan_id}/delete",
                             data={"csrf_token": self.token, "next": "/history?type=url&page=2"})
        self.assertEqual(r.headers["Location"], "/history?type=url&page=2")

    def _seed_row(self):
        con = sqlite3.connect(self.app.config["DATABASE"])
        con.execute(
            "INSERT INTO scans (scan_type, input_text, verdict, summary, details_json, is_demo, created_at)"
            " VALUES ('message','seed','safe','seed','{}',0,'2026-12-20T09:00:00+00:00')")
        con.commit()
        row_id = con.execute("SELECT MAX(id) FROM scans").fetchone()[0]
        con.close()
        return row_id


class InputValidationTests(Base):
    def test_oversized_image_file_is_rejected_with_400(self):
        self.app.config["MAX_IMAGE_BYTES"] = 10
        for path in ("/api/ocr/extract", "/api/scan/screenshot", "/api/scan/qr"):
            r = multipart(self.client, path, self.h)
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("too large", r.get_json()["error"].lower(), path)
        self.assertEqual(self.raw_rows(), [])

    def test_request_over_hard_content_length_returns_413_json(self):
        self.app.config["MAX_CONTENT_LENGTH"] = 100
        r = multipart(self.client, "/api/scan/qr", self.h, payload=png_bytes())
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.get_json()["ok"], False)
        self.assertIn("too large", r.get_json()["error"].lower())

    def test_huge_image_dimensions_are_rejected_before_decoding(self):
        self.app.config["MAX_IMAGE_PIXELS"] = 100
        for path in ("/api/ocr/extract", "/api/scan/screenshot", "/api/scan/qr"):
            r = multipart(self.client, path, self.h)          # 40 x 40 = 1600 pixels > 100
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("dimensions", r.get_json()["error"], path)
        self.assertEqual(self.raw_rows(), [])

    def test_validator_rejects_a_real_decompression_bomb_sized_png(self):
        bomb = png_with_size(5001, 5001)                      # 25,010,001 pixels > 25,000,000 limit
        with self.assertRaises(ValidationError) as ctx:
            validate_image(FileStorage(stream=io.BytesIO(bomb), filename="bomb.png"),
                           5 * 1024 * 1024, {"PNG"}, max_pixels=25_000_000)
        self.assertIn("dimensions", str(ctx.exception))
        # The same bytes are fine when the pixel limit is raised: the check really uses the limit.
        data, fmt = validate_image(FileStorage(stream=io.BytesIO(bomb), filename="bomb.png"),
                                   5 * 1024 * 1024, {"PNG"}, max_pixels=30_000_000)
        self.assertEqual(fmt, "PNG")
        self.assertEqual(data, bomb)

    def test_path_traversal_filename_is_handled_in_memory_only(self):
        fake_qr = {"found": False, "count": 0, "items": [], "backends_available": ["opencv"],
                   "backends_used": [], "notes": ["No readable QR code was found in this image."],
                   "variants_tried": []}
        with mock.patch.object(qr_detector, "detect_qr", return_value=fake_qr):
            r = multipart(self.client, "/api/scan/qr", self.h, filename="..\\..\\..\\evil.png")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["result"]["verdict"], "not_analyzed")
        leftovers = []
        for root, _dirs, files in os.walk(self.tmp.name):
            leftovers.extend(os.path.join(root, f) for f in files if "evil" in f.lower())
        self.assertEqual(leftovers, [])
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp.name), "evil.png")))

        r = multipart(self.client, "/api/scan/qr", self.h, filename="../../evil.gif", payload=b"not an image")
        self.assertEqual(r.status_code, 400)
        self.assertIn("not a valid image", r.get_json()["error"].lower())

    def test_invalid_json_types_return_400_and_save_nothing(self):
        r = self.client.post("/api/scan/message", data="not-json", headers={**self.h, "Content-Type": "application/json"})
        self.assertEqual(r.status_code, 400)
        self.inject("message", MSG_OK)
        for bad in ({"text": 123}, {"text": None}, {"text": ["hello"]}, {"text": {"a": 1}}):
            self.assertEqual(self.post_json("/api/scan/message", bad).status_code, 400, bad)
        self.inject("url", URL_OK)
        for bad in ({"url": 42}, {"url": ["https://example.com"]}, {"url": None}):
            self.assertEqual(self.post_json("/api/scan/url", bad).status_code, 400, bad)
        self.assertEqual(self.post_json("/api/scan/screenshot", {"text": 42}).status_code, 400)
        self.assertEqual(self.raw_rows(), [])

    def test_message_and_url_length_boundaries(self):
        self.inject("message", MSG_OK)
        ok_text = "a" * 5000
        self.assertEqual(self.post_json("/api/scan/message", {"text": ok_text}).status_code, 200)
        self.assertEqual(self.post_json("/api/scan/message", {"text": ok_text + "a"}).status_code, 400)
        self.assertEqual(self.post_json("/api/scan/message", {"text": "abcd"}).status_code, 400)
        self.inject("url", URL_OK)
        long_ok = "https://example.com/" + "a" * 2020
        self.assertLessEqual(len(long_ok), 2048)
        self.assertEqual(self.post_json("/api/scan/url", {"url": long_ok}).status_code, 200)
        self.assertEqual(self.post_json("/api/scan/url", {"url": long_ok + "a" * 100}).status_code, 400)

    def test_unknown_ocr_engine_is_rejected_with_400(self):
        for path in ("/api/ocr/extract", "/api/scan/screenshot"):
            with mock.patch("ocr_engine.extract_text") as fake_ocr:
                r = multipart(self.client, path, self.h, extra={"engine": "magic-engine"})
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("Unknown OCR engine", r.get_json()["error"], path)
            fake_ocr.assert_not_called()

    def test_invalid_scan_ids_return_404(self):
        for path in ("/history/0", "/history/99999", "/history/-1", "/history/1%20OR%201=1"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, path)
            r.close()


class NoNetworkSafetyTests(Base):
    def test_url_qr_and_screenshot_scans_never_open_links(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_PHISH)
        link = "https://login-verify.example.org/account?token=SECRET123"
        qr_items = [{"content": link, "found_by": ["opencv"]},
                    {"content": "Your OTP is 123456. Do not share it.", "found_by": ["pyzbar"]}]
        fake_qr = {"found": True, "count": 2, "items": qr_items, "backends_available": ["opencv", "pyzbar"],
                   "backends_used": ["opencv", "pyzbar"], "notes": [], "variants_tried": []}
        with mock.patch("socket.socket.connect", side_effect=AssertionError("outbound network used")):
            r_url = self.post_json("/api/scan/url", {"url": link})
            self.assertEqual(r_url.status_code, 200)
            self.assertFalse(r_url.get_json()["result"]["url_opened"])
            self.assertEqual(r_url.get_json()["result"]["domain"], "login-verify.example.org")

            r_shot = self.post_json("/api/scan/screenshot", {"text": "URGENT: verify your account " + link})
            self.assertEqual(r_shot.status_code, 200)
            shot = r_shot.get_json()["result"]
            self.assertFalse(shot["url_opened"])
            url_items = [a for a in shot["analyses"] if a.get("content_type") == "url"]
            self.assertTrue(url_items)
            self.assertTrue(all(item["url_opened"] is False for item in url_items))

            with mock.patch.object(qr_detector, "detect_qr", return_value=fake_qr):
                r_qr = multipart(self.client, "/api/scan/qr", self.h, filename="codes.png")
            self.assertEqual(r_qr.status_code, 200)
            qr = r_qr.get_json()["result"]
            self.assertEqual(qr["verdict"], "scam")
            self.assertFalse(qr["url_opened"])
            self.assertEqual({a["content_type"] for a in qr["analyses"]}, {"url", "text"})
        # Only minimal non-personal data is stored: domains only, no paths or tokens.
        rows = self.raw_rows()
        self.assertEqual(len(rows), 3)
        blob = json.dumps([dict(r) for r in rows], ensure_ascii=False)
        self.assertNotIn("SECRET123", blob)
        self.assertNotIn("/account", blob)
        self.assertNotIn("123456", blob)

    def test_qr_image_without_codes_is_not_analysed_not_faked(self):
        self.inject("message", MSG_OK)
        self.inject("url", URL_OK)
        fake_qr = {"found": False, "count": 0, "items": [], "backends_available": ["opencv"],
                   "backends_used": [], "notes": ["No readable QR code was found in this image."],
                   "variants_tried": []}
        with mock.patch.object(qr_detector, "detect_qr", return_value=fake_qr):
            r = multipart(self.client, "/api/scan/qr", self.h)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["result"]["verdict"], "not_analyzed")
        self.assertIn("no readable qr code found", self.raw_rows()[0]["summary"].lower())
        self.assertIn("recommended_action", d["result"])

    def test_screenshot_upload_runs_mocked_ocr_then_real_analysis_logic(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_PHISH)
        secret = "771199"
        extracted = {
            "text": f"URGENT: Your account will be blocked, share OTP {secret} now. Verify at https://login-verify.example.org/reset?token=SECRETLINK",
            "engine": "tesseract", "engine_requested": "auto", "engine_used": "tesseract",
            "languages_used": ["eng", "hin"], "languages_missing": [], "preprocessing": ["grayscale"],
            "variant_used": "processed_gray", "ocr_confidence": 0.91, "notes": [], "attempts": [],
        }
        with mock.patch("ocr_engine.extract_text", return_value=extracted):
            r = multipart(self.client, "/api/scan/screenshot", self.h)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["result"]["verdict"], "scam")
        self.assertEqual(d["result"]["url_opened"], False)
        row = [x for x in self.raw_rows() if x["id"] == d["scan_id"]][0]
        self.assertEqual(row["scan_type"], "screenshot")
        self.assertNotIn(secret, row["details_json"])           # OCR text is never stored
        self.assertNotIn("SECRETLINK", row["details_json"])     # no URL path or query
        self.assertNotIn("/reset", row["details_json"])
        self.assertIn("login-verify.example.org", row["details_json"])   # only the domain is kept
        stored = json.loads(row["details_json"])
        self.assertEqual(stored["ocr"]["engine_used"], "tesseract")
        self.assertEqual(stored["ocr"]["languages_used"], ["eng", "hin"])


class DatabaseOperationTests(Base):
    def test_schema_has_indexes_and_recent_query_is_lightweight(self):
        con = sqlite3.connect(self.app.config["DATABASE"])
        indexes = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        con.close()
        for name in ("idx_scans_created", "idx_scans_type", "idx_scans_verdict"):
            self.assertIn(name, indexes, name)
        with self.app.test_request_context("/"):
            self.assertEqual(database.get_recent(5), [])
        self.inject("message", MSG_OK)
        self.post_json("/api/scan/message", {"text": "A perfectly normal message"})
        with self.app.test_request_context("/"):
            rows = database.get_recent(5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0].keys()), {"id", "scan_type", "input_text", "verdict", "created_at"})

    def test_sql_injection_attempts_in_history_are_harmless(self):
        self.inject("message", MSG_OK)
        self.inject("url", URL_PHISH)
        self.post_json("/api/scan/message", {"text": "A perfectly normal message"})
        self.post_json("/api/scan/url", {"url": "https://bad.example.org/x"})
        attempts = ["' OR 1=1 --", "%' OR '1'='1", "'; DROP TABLE scans;--", '" OR ""="',
                    "x'); DELETE FROM scans; --"]
        for term in attempts:
            r = self.client.get("/history", query_string={"q": term})
            self.assertEqual(r.status_code, 200, term)
            self.assertNotIn("Traceback", r.get_data(as_text=True))
            r.close()
        r = self.client.get("/history", query_string={"type": "url' OR '1'='1", "verdict": "scam' --"})
        self.assertEqual(r.status_code, 200)
        r.close()
        self.assertEqual(len(self.raw_rows()), 2)             # table intact, both rows still there
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 2)

    def test_database_connection_has_busy_timeout(self):
        with self.app.test_request_context("/"):
            db = database.get_db()
            try:
                self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 10000)
            finally:
                database.close_db()


class InferenceHelperTests(unittest.TestCase):
    """Checks the real model wrapper logic with a tiny fake tokenizer/model (no downloads)."""

    def tearDown(self):
        model_loader._reset_for_tests()

    def test_classifier_tokenizes_once_and_truncates(self):
        import torch

        class DummyTokenizer:
            def __init__(self, length):
                self.length = length
                self.calls = 0

            def __call__(self, text, **kwargs):
                self.calls += 1
                ids = list(range(1, self.length + 1))
                return {"input_ids": ids, "attention_mask": [1] * len(ids)}

        class DummyModel:
            def __init__(self):
                self.seen = None

            def __call__(self, **inputs):
                self.seen = inputs

                class Out:
                    logits = torch.tensor([[0.2, 2.0]])
                return Out()

        tok = DummyTokenizer(12)
        mdl = DummyModel()
        clf = model_loader.Classifier(tok, mdl, {0: "legitimate", 1: "phishing"}, max_tokens=5)
        out = clf.predict("some long text " * 50)
        self.assertEqual(tok.calls, 1)                        # one tokenizer pass, not two
        self.assertEqual(tuple(mdl.seen["input_ids"].shape), (1, 5))
        self.assertTrue(out["truncated"])
        self.assertEqual(out["tokens"], 5)
        self.assertEqual(set(out["probabilities"]), {"legitimate", "phishing"})
        self.assertEqual(out["probabilities"]["phishing"],
                         max(out["probabilities"].values()))
        self.assertAlmostEqual(sum(out["probabilities"].values()), 1.0, places=5)
        self.assertIsNotNone(clf._predict_lock)               # CPU inference serialised

        tok_short = DummyTokenizer(4)
        clf_short = model_loader.Classifier(tok_short, DummyModel(),
                                            {0: "legitimate", 1: "phishing"}, max_tokens=5)
        short = clf_short.predict("short text")
        self.assertFalse(short["truncated"])
        self.assertEqual(short["tokens"], 4)

    def test_configure_keeps_a_loaded_model_when_model_id_is_unchanged(self):
        spec_a = model_loader.ModelSpec("demo", "Demo", "org/model-a", frozenset({"x"}))
        model_loader.configure("cache-a", [spec_a])
        model_loader._inject_for_tests("demo", object())
        self.assertEqual(model_loader.get_status("demo")["state"], "ready")
        model_loader.configure("cache-a", [spec_a])           # same model id: keep the loaded instance
        self.assertEqual(model_loader.get_status("demo")["state"], "ready")
        spec_b = model_loader.ModelSpec("demo", "Demo", "org/model-b", frozenset({"x"}))
        model_loader.configure("cache-a", [spec_b])           # different model id: start fresh
        self.assertEqual(model_loader.get_status("demo")["state"], "not_loaded")
        self.assertEqual(model_loader.get_status("demo")["model_id"], "org/model-b")


class WorkflowIntegrationTests(Base):
    def test_all_four_workflows_end_to_end_with_mocked_inference(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_PHISH)
        # 1. Message
        r1 = self.post_json("/api/scan/message", {"text": "URGENT: share your OTP now", "request_id": "flow-msg-1"})
        self.assertEqual(r1.status_code, 200)
        # 2. URL
        r2 = self.post_json("/api/scan/url", {"url": "https://login-bank.example.org/a", "request_id": "flow-url-1"})
        self.assertEqual(r2.status_code, 200)
        # 3. Screenshot (reviewed OCR text from the browser flow)
        r3 = self.post_json("/api/scan/screenshot", {"text": "Your bank account will be blocked, click now",
                                                     "request_id": "flow-shot-1",
                                                     "ocr": {"engine_used": "tesseract", "languages_used": ["eng"]}})
        self.assertEqual(r3.status_code, 200)
        # 4. QR (decoder mocked, analysis logic and models are the real code paths with FakeClassifier)
        fake_qr = {"found": True, "count": 1, "items": [{"content": "https://login-bank.example.org/qr",
                                                          "found_by": ["opencv"]}],
                   "backends_available": ["opencv"], "backends_used": ["opencv"],
                   "notes": [], "variants_tried": []}
        with mock.patch.object(qr_detector, "detect_qr", return_value=fake_qr):
            r4 = multipart(self.client, "/api/scan/qr", self.h, extra={"request_id": "flow-qr-1"})
        self.assertEqual(r4.status_code, 200)

        stats = self.client.get("/api/stats").get_json()
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["by_type"], {"message": 1, "url": 1, "screenshot": 1, "qr": 1})
        self.assertEqual(stats["scam"], 4)

        html = self.client.get("/history").get_data(as_text=True)
        for scan_id in (r1.get_json()["scan_id"], r2.get_json()["scan_id"],
                        r3.get_json()["scan_id"], r4.get_json()["scan_id"]):
            self.assertIn(f"#{scan_id}", html)
            detail = self.client.get(f"/history/{scan_id}")
            self.assertEqual(detail.status_code, 200)
            self.assertIn("Recommended safety action", detail.get_data(as_text=True))
            detail.close()
        self.assertEqual(self.client.get("/").status_code, 200)
        dashboard = self.client.get("/").get_data(as_text=True)
        for needle in ('id="stat-total">4<', 'id="stat-scam">4<', 'id="stat-message">1<',
                       'id="stat-url">1<', 'id="stat-screenshot">1<', 'id="stat-qr">1<'):
            self.assertIn(needle, dashboard, needle)
        r = self.client.post("/history/clear", data={"csrf_token": self.token})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 0)


if __name__ == "__main__":
    unittest.main()
