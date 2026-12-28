"""Automated tests for the application plumbing. Run:  python -m unittest discover -s tests -v

IMPORTANT: these tests use FakeClassifier, a test double that stands in for the real Hugging Face
models so the tests are fast and work offline. It exists ONLY in this test file; the application
never uses it. Real-model behaviour is checked by check_models.py and tests/test_live_models.py."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image

import database
import message_detector
import model_loader
import samples
import url_detector
from app import create_app


class FakeClassifier:
    """Test double. Returns fixed, known probabilities so tests can check exact pass-through."""

    def __init__(self, probs, truncated=False):
        self.probs, self.truncated = probs, truncated
        self.calls = 0

    def predict(self, text):
        self.calls += 1
        return {"probabilities": dict(self.probs), "truncated": self.truncated, "tokens": 512}


MSG_FRAUD = {"fraud": 0.91, "spam": 0.06, "legitimate": 0.03}
MSG_SPAM = {"fraud": 0.10, "spam": 0.70, "legitimate": 0.20}
MSG_OK = {"fraud": 0.02, "spam": 0.03, "legitimate": 0.95}
URL_PHISH = {"legitimate": 0.12, "phishing": 0.88}
URL_OK = {"legitimate": 0.97, "phishing": 0.03}


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buf, "PNG")
    return buf.getvalue()


def gif_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, "GIF")
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        model_loader._reset_for_tests()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(self.tmp.name, "t.db"),
            "MODEL_CACHE_DIR": os.path.join(self.tmp.name, "cache"),
            "MESSAGE_MODEL_ID": os.path.join(self.tmp.name, "no-such-message-model"),
            "URL_MODEL_ID": os.path.join(self.tmp.name, "no-such-url-model"),
        })
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as s:
            self.token = s["csrf"]
        self.h = {"X-CSRF-Token": self.token}

    def tearDown(self):
        self.tmp.cleanup()

    def inject(self, key, probs, **kw):
        fake = FakeClassifier(probs, **kw)
        model_loader._inject_for_tests(key, fake)
        return fake

    def post_json(self, url, payload, headers=None):
        return self.client.post(url, json=payload, headers=self.h if headers is None else headers)

    def raw_rows(self):
        con = sqlite3.connect(self.app.config["DATABASE"])
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM scans").fetchall()
        con.close()
        return rows


class PageTests(Base):
    def test_all_pages_load(self):
        for path in ["/", "/message", "/url", "/screenshot", "/qr", "/history", "/about"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertEqual(self.client.get("/nope").status_code, 404)

    def test_empty_dashboard(self):
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 0)

    def test_csrf_required(self):
        self.inject("message", MSG_OK)
        self.assertEqual(self.post_json("/api/scan/message", {"text": "hello there friend"}, headers={}).status_code, 400)
        self.assertEqual(self.client.post("/api/models/message/load").status_code, 400)


class MessageDetectionTests(Base):
    def test_label_mapping_and_confidence_passthrough(self):
        cases = [(MSG_FRAUD, "fraud", "scam", "Potential Scam", 0.91),
                 (MSG_SPAM, "spam", "suspicious", "Suspicious", 0.70),
                 (MSG_OK, "legitimate", "safe", "Likely Safe", 0.95)]
        for probs, pred, verdict, label, conf in cases:
            self.inject("message", probs)
            d = self.post_json("/api/scan/message", {"text": "Sample message text here"}).get_json()
            r = d["result"]
            self.assertTrue(d["ok"])
            self.assertEqual((r["model_prediction"], r["verdict"], r["label"]), (pred, verdict, label))
            self.assertEqual(r["confidence"], conf)               # exactly the model's number
            self.assertEqual(r["probabilities"], probs)
            self.assertFalse(r["is_demo"])
            self.assertEqual(d["verdict_label"], label)
            self.assertIn("explanation", r)

    def test_sample_set_english_hindi_mixed(self):
        fake = self.inject("message", MSG_SPAM)
        for name, text in samples.MESSAGES:
            r = self.post_json("/api/scan/message", {"text": text})
            self.assertEqual(r.status_code, 200, name)
        self.assertEqual(fake.calls, len(samples.MESSAGES))

    def test_script_detection_and_indicators(self):
        self.inject("message", MSG_FRAUD)
        hi = self.post_json("/api/scan/message", {"text": samples.MESSAGES[3][1]}).get_json()["result"]
        self.assertEqual(hi["language"], "Hindi")
        self.assertTrue(hi["indicators"])                         # keyword indicators, labelled as non-model
        self.assertIn("not by the AI model", hi["indicators_note"])
        mixed = self.post_json("/api/scan/message", {"text": samples.MESSAGES[5][1]}).get_json()["result"]
        self.assertTrue(mixed["language"].startswith("Mixed"))
        en = self.post_json("/api/scan/message", {"text": samples.MESSAGES[0][1]}).get_json()["result"]
        self.assertEqual(en["language"], "English")

    def test_long_message_truncation_is_reported(self):
        self.inject("message", MSG_OK, truncated=True)
        r = self.post_json("/api/scan/message", {"text": "word " * 900}).get_json()["result"]
        self.assertTrue(r["truncated"])
        self.assertTrue(any("only the first" in n for n in r["notes"]))

    def test_validation(self):
        self.inject("message", MSG_OK)
        for bad in [{"text": "   "}, {"text": "x" * 6000}, {}, {"text": "hi"}]:
            self.assertEqual(self.post_json("/api/scan/message", bad).status_code, 400)

    def test_model_is_loaded_once_and_reused(self):
        fake = self.inject("message", MSG_OK)
        first = model_loader.get_classifier("message")
        for _ in range(3):
            self.post_json("/api/scan/message", {"text": "Another normal note"})
        self.assertIs(model_loader.get_classifier("message"), first)
        self.assertIs(first, fake)
        self.assertEqual(fake.calls, 3)


class UrlDetectionTests(Base):
    def test_mapping_and_confidence(self):
        self.inject("url", URL_PHISH)
        r = self.post_json("/api/scan/url", {"url": samples.URLS[2][1]}).get_json()["result"]
        self.assertEqual((r["model_prediction"], r["verdict"], r["label"], r["confidence"]), ("phishing", "scam", "Potential Scam", 0.88))
        self.assertIn("not a guarantee of safety", r["notice"])
        self.assertFalse(r["url_opened"])
        self.assertTrue(r["indicators"])
        self.inject("url", URL_OK)
        r = self.post_json("/api/scan/url", {"url": samples.URLS[0][1]}).get_json()["result"]
        self.assertEqual((r["model_prediction"], r["verdict"], r["label"], r["confidence"]), ("legitimate", "safe", "Likely Safe", 0.97))
        self.assertIn("not a guarantee of safety", r["notice"])

    def test_model_receives_the_raw_url_string(self):
        seen = []
        fake = self.inject("url", URL_OK)
        orig = fake.predict
        fake.predict = lambda t: (seen.append(t), orig(t))[1]
        self.post_json("/api/scan/url", {"url": "  www.python.org/downloads  "})
        self.assertEqual(seen, ["www.python.org/downloads"])

    def test_invalid_urls_rejected_before_model(self):
        fake = self.inject("url", URL_OK)
        for bad in samples.INVALID_URLS:
            self.assertEqual(self.post_json("/api/scan/url", {"url": bad}).status_code, 400, bad)
        self.assertEqual(fake.calls, 0)


class ModelAvailabilityTests(Base):
    def test_unavailable_model_gives_clear_error_and_no_fake_result(self):
        status = model_loader.load_now("message")                   # real loader, nonexistent model
        self.assertEqual(status["state"], "error")
        r = self.post_json("/api/scan/message", {"text": "URGENT share your OTP now"})
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(d["ok"])
        self.assertEqual(d["model_state"], "error")
        self.assertNotIn("result", d)
        self.assertEqual(self.raw_rows(), [])                       # nothing saved, nothing invented

    def test_one_model_failing_does_not_break_the_other(self):
        model_loader.load_now("url")                                # fails (nonexistent)
        self.inject("message", MSG_FRAUD)
        self.assertEqual(self.post_json("/api/scan/message", {"text": "Share your OTP now please"}).status_code, 200)
        self.assertEqual(self.post_json("/api/scan/url", {"url": "https://example.com"}).status_code, 503)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/history").status_code, 200)

    def test_loading_state_message(self):
        with model_loader._lock:
            h = model_loader._registry["message"]
            h.state = model_loader.STATE_LOADING
        r = self.post_json("/api/scan/message", {"text": "A perfectly normal text"})
        self.assertEqual((r.status_code, r.get_json()["model_state"]), (503, "loading"))

    def test_status_endpoint_and_retry(self):
        st = self.client.get("/api/models/status").get_json()
        self.assertEqual(set(st), {"message", "url"})
        self.assertEqual(self.client.post("/api/models/bogus/load", headers=self.h).status_code, 404)
        model_loader.load_now("url")
        r = self.client.post("/api/models/url/load", headers=self.h)
        self.assertEqual(r.status_code, 200)

    def test_unknown_labels_are_refused_not_guessed(self):
        spec = message_detector.make_spec("x")
        with self.assertRaises(model_loader.ModelLabelError):
            model_loader._normalise_labels({0: "LABEL_0", 1: "LABEL_1", 2: "LABEL_2"}, spec)
        ok = model_loader._normalise_labels({0: "Fraud", 1: " SPAM", 2: "legitimate"}, spec)
        self.assertEqual(set(ok.values()), {"fraud", "spam", "legitimate"})


class DatabaseTests(Base):
    def test_minimal_storage_no_message_text(self):
        self.inject("message", MSG_FRAUD)
        secret = "ZQX-private-9876 call 9999999999"
        self.post_json("/api/scan/message", {"text": f"Your OTP is {secret}, share it urgently"})
        row = self.raw_rows()[0]
        blob = json.dumps(dict(row), ensure_ascii=False)
        self.assertNotIn("ZQX-private", blob)
        self.assertNotIn("9999999999", blob)
        self.assertEqual((row["scan_type"], row["verdict"], row["model_prediction"], row["confidence"], row["is_demo"]),
                         ("message", "scam", "fraud", 0.91, 0))
        self.assertTrue(row["created_at"])

    def test_url_stores_only_domain(self):
        self.inject("url", URL_PHISH)
        self.post_json("/api/scan/url", {"url": "https://login.example.org/reset?token=SECRETTOKEN123&u=me"})
        row = self.raw_rows()[0]
        blob = json.dumps(dict(row))
        self.assertNotIn("SECRETTOKEN123", blob)
        self.assertEqual(row["input_text"], "login.example.org")
        self.assertEqual((row["verdict"], row["confidence"]), ("scam", 0.88))

    def test_history_stats_clear(self):
        self.inject("message", MSG_OK); self.inject("url", URL_PHISH)
        self.post_json("/api/scan/message", {"text": "Hello, a normal note for you"})
        self.post_json("/api/scan/url", {"url": "https://bad.example.org"})
        stats = self.client.get("/api/stats").get_json()
        self.assertEqual((stats["total"], stats["safe"], stats["scam"]), (2, 1, 1))
        page = self.client.get("/history").get_data(as_text=True)
        self.assertIn("95.0%", page); self.assertIn("88.0%", page)
        self.assertEqual(self.client.post("/history/clear", data={"csrf_token": self.token}).status_code, 302)
        self.assertEqual(self.client.get("/api/stats").get_json()["total"], 0)

    def test_phase1_database_is_upgraded(self):
        path = os.path.join(self.tmp.name, "old.db")
        con = sqlite3.connect(path)
        con.executescript("""CREATE TABLE scans (id INTEGER PRIMARY KEY AUTOINCREMENT, scan_type TEXT NOT NULL,
            input_text TEXT NOT NULL, verdict TEXT NOT NULL, summary TEXT NOT NULL, details_json TEXT NOT NULL DEFAULT '{}',
            is_demo INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
            INSERT INTO scans (scan_type,input_text,verdict,summary,created_at) VALUES ('url','x.com','safe','old','2026-12-18T10:00:00+00:00');""")
        con.commit(); con.close()
        app = create_app({"TESTING": True, "DATABASE": path, "MODEL_CACHE_DIR": self.tmp.name})
        con = sqlite3.connect(path)
        cols = {r[1] for r in con.execute("PRAGMA table_info(scans)")}
        con.close()
        self.assertTrue({"confidence", "model_prediction", "model_id"} <= cols)
        self.assertEqual(app.test_client().get("/history").status_code, 200)

    def test_html_is_escaped(self):
        self.inject("url", URL_OK)
        self.post_json("/api/scan/url", {"url": "https://<script>x.example.org"})
        self.assertNotIn(b"<script>x", self.client.get("/history").data)


class ImageValidationTests(Base):
    def test_invalid_images_are_rejected_before_any_analysis(self):
        endpoints = ("/api/ocr/extract", "/api/scan/screenshot", "/api/scan/qr")
        for ep in endpoints:
            for payload, name in ((b"nope", "a.png"), (b"", "empty.png"), (gif_bytes(), "a.gif")):
                r = self.client.post(ep, data={"image": (io.BytesIO(payload), name)}, headers=self.h,
                                     content_type="multipart/form-data")
                self.assertEqual(r.status_code, 400, (ep, name))
            missing = self.client.post(ep, data={}, headers=self.h, content_type="multipart/form-data")
            self.assertEqual(missing.status_code, 400, ep)
        self.assertEqual(self.raw_rows(), [])


if __name__ == "__main__":
    unittest.main()
