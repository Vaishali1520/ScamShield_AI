"""LIVE tests for Phase 3: real EasyOCR + real Phase 2 AI models through the whole pipeline.

Skipped by default, because they download models (EasyOCR on first run, and the two Hugging Face
models from Phase 2) and are slow. Run on your PC with internet:

    set SCAMSHIELD_RUN_LIVE_TESTS=1
    python -m unittest tests.test_live_phase3 -v

They check the structure and sanity of the real outputs (probabilities, verdict mapping, link
safety), not specific verdicts - the models can be wrong and never guarantee safety.
"""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import content_analyzer
import image_processor
import model_loader
import ocr_engine
import qr_detector
from app import create_app
from config import Config

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
LIVE = os.environ.get("SCAMSHIELD_RUN_LIVE_TESTS") == "1"
QR_AVAILABLE = qr_detector.qr_status()["available"]


def asset(name):
    with open(os.path.join(ASSETS, name), "rb") as fh:
        return fh.read()


def devanagari(text):
    return any("\u0900" <= ch <= "\u097F" for ch in text)


@unittest.skipUnless(LIVE, "set SCAMSHIELD_RUN_LIVE_TESTS=1 to run")
@unittest.skipUnless(ocr_engine.easyocr_info()["installed"], "easyocr is not installed")
class LiveEasyOcrTests(unittest.TestCase):
    def test_easyocr_english_hindi_and_mixed(self):
        cases = (("screenshot_en.png", False), ("screenshot_hi.png", True), ("screenshot_mixed.png", True))
        for name, needs_devanagari in cases:
            image = image_processor.load_image(asset(name))
            out = ocr_engine.extract_text(image, engine="easyocr")
            self.assertEqual(out["engine_used"], "easyocr", name)
            self.assertTrue(out["text"].strip(), name)
            self.assertEqual(out["languages_used"], ["en", "hi"], name)
            self.assertEqual(out["languages_missing"], [], name)
            self.assertIsNotNone(out["ocr_confidence"], name)
            self.assertGreater(out["ocr_confidence"], 0.2, name)
            if needs_devanagari:
                self.assertTrue(devanagari(out["text"]), name)
            else:
                self.assertIn("URGENT", out["text"], name)
            self.assertTrue(out["preprocessing"], name)
        info = ocr_engine.easyocr_info()
        self.assertTrue(info["ready"])
        self.assertEqual(info["state"], "ready")


@unittest.skipUnless(LIVE, "set SCAMSHIELD_RUN_LIVE_TESTS=1 to run")
class LivePhase3PipelineTests(unittest.TestCase):
    """Real OCR / QR decoding + the real Phase 2 Hugging Face models through the Flask API."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(cls.tmp.name, "t.db"),
            "MODEL_CACHE_DIR": Config.MODEL_CACHE_DIR,
        })
        for key in ("message", "url"):
            status = model_loader.load_now(key)
            assert status["state"] == model_loader.STATE_READY, status

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as s:
            self.token = s["csrf"]
        self.h = {"X-CSRF-Token": self.token}

    def post_image(self, url, data, filename="shot.png", extra=None):
        form = {"image": (io.BytesIO(data), filename)}
        if extra:
            form.update(extra)
        return self.client.post(url, data=form, headers=self.h, content_type="multipart/form-data")

    def raw_rows(self):
        con = sqlite3.connect(self.app.config["DATABASE"])
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM scans ORDER BY id").fetchall()
        con.close()
        return rows

    def check_model_item(self, item, labels):
        self.assertTrue(item["analyzed"])
        self.assertFalse(item["is_demo"])
        self.assertEqual(set(item["probabilities"]), labels)
        self.assertAlmostEqual(sum(item["probabilities"].values()), 1.0, places=3)
        self.assertEqual(item["model_prediction"], max(item["probabilities"], key=item["probabilities"].get))
        self.assertAlmostEqual(item["confidence"], item["probabilities"][item["model_prediction"]], places=5)
        self.assertIn(item["verdict"], {"safe", "suspicious", "scam"})
        self.assertTrue(item["explanation"])
        self.assertTrue(item["model_id"])

    # ---- QR scanner: real decoding + real models ----
    @unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
    def test_qr_with_link_end_to_end(self):
        r = self.post_image("/api/scan/qr", asset("qr_url.png"), "qr_url.png")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["result"]
        self.assertEqual(res["scan_kind"], "qr")
        self.assertEqual((res["qr"]["found"], res["qr"]["count"]), (True, 1))
        self.assertEqual(res["qr_items"][0]["content"], "https://login-verify.example.com/account")
        self.assertEqual(res["qr_items"][0]["kind"], "url")
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["url"])
        item = res["analyses"][0]
        self.check_model_item(item, {"legitimate", "phishing"})
        self.assertFalse(item["url_opened"])
        self.assertFalse(res["url_opened"])
        self.assertEqual(res["domain"], "login-verify.example.com")
        self.assertEqual(r.get_json()["verdict_label"], res["label"])
        row = self.raw_rows()[-1]
        self.assertEqual((row["scan_type"], row["input_text"], row["is_demo"]),
                         ("qr", "QR link: login-verify.example.com", 0))
        blob = json.dumps(dict(row))
        self.assertNotIn("/account", blob)

    @unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
    def test_qr_with_text_end_to_end(self):
        r = self.post_image("/api/scan/qr", asset("qr_text.png"), "qr_text.png")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["result"]
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["text"])
        self.check_model_item(res["analyses"][0], {"fraud", "spam", "legitimate"})
        self.assertTrue(res["indicators"])
        self.assertIn("not by the AI model", res["indicators_note"])
        row = self.raw_rows()[-1]
        self.assertEqual(row["input_text"], "QR text (48 characters)")
        self.assertNotIn("123456", json.dumps(dict(row)))

    @unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
    def test_two_qr_codes_end_to_end(self):
        r = self.post_image("/api/scan/qr", asset("qr_multi.png"), "qr_multi.png")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["result"]
        self.assertEqual(res["qr"]["count"], 2)
        self.assertEqual(set(a["content_type"] for a in res["analyses"]), {"text", "url"})
        for item in res["analyses"]:
            labels = {"legitimate", "phishing"} if item["content_type"] == "url" else {"fraud", "spam", "legitimate"}
            self.check_model_item(item, labels)
        severity = {"scam": 3, "suspicious": 2, "safe": 1}
        expected = max(range(len(res["analyses"])),
                       key=lambda i: (severity[res["analyses"][i]["verdict"]], res["analyses"][i]["confidence"]))
        self.assertEqual(res["primary_index"], expected)
        self.assertEqual(res["verdict"], res["analyses"][expected]["verdict"])
        self.assertTrue(any("2 separate analyses" in n for n in res["notes"]))
        self.assertFalse(res["url_opened"])

    @unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
    def test_image_without_qr_code_end_to_end(self):
        r = self.post_image("/api/scan/qr", asset("no_qr.png"), "no_qr.png")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["result"]
        self.assertEqual((res["verdict"], res["label"]), ("not_analyzed", "No readable QR code found"))
        self.assertEqual(res["analyses"], [])
        self.assertEqual(res["qr"]["count"], 0)
        self.assertTrue(res["reasons"])

    # ---- Screenshot scanner: real OCR + real models ----
    def ocr_engine_available(self):
        status = ocr_engine.ocr_status()
        tess = status["tesseract"]
        easy = status["easyocr"]
        return bool(tess["available"] or easy["installed"]), status

    def test_screenshot_review_then_scan_end_to_end(self):
        available, status = self.ocr_engine_available()
        if not available:
            self.skipTest("no OCR engine is installed on this computer")
        before = len(self.raw_rows())
        r = self.post_image("/api/ocr/extract", asset("screenshot_en.png"), "screenshot_en.png", extra={"engine": "auto"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertTrue(d["ok"])
        self.assertIn("URGENT", d["text"])
        self.assertIn("KYC", d["text"])
        self.assertIn(d["ocr"]["engine_used"], ("tesseract", "easyocr"))
        self.assertEqual(d["image"]["format"], "PNG")
        self.assertEqual(len(self.raw_rows()), before)     # step 1 is not saved

        r2 = self.client.post("/api/scan/screenshot", json={"text": d["text"]}, headers=self.h)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        res = r2.get_json()["result"]
        self.assertEqual(res["scan_kind"], "screenshot")
        self.assertEqual(res["extracted_text"], d["text"])
        types = [a["content_type"] for a in res["analyses"]]
        self.assertEqual(types[0], "text")
        if any("example.com" in a.get("content", "") for a in res["analyses"]):
            self.assertIn("url", types)
        for item in res["analyses"]:
            labels = {"legitimate", "phishing"} if item["content_type"] == "url" else {"fraud", "spam", "legitimate"}
            self.check_model_item(item, labels)
        self.assertFalse(res["url_opened"])
        self.assertEqual(res["notice"], content_analyzer.SCREENSHOT_NOTICE)
        row = self.raw_rows()[-1]
        self.assertEqual(row["scan_type"], "screenshot")
        self.assertTrue(row["input_text"].startswith("Screenshot OCR text ("))
        blob = json.dumps(dict(row))
        self.assertNotIn("URGENT", blob)
        self.assertNotIn("/verify", blob)

    def test_screenshot_one_step_multipart_end_to_end(self):
        available, _status = self.ocr_engine_available()
        if not available:
            self.skipTest("no OCR engine is installed on this computer")
        r = self.post_image("/api/scan/screenshot", asset("screenshot_en.png"), "screenshot_en.png")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = r.get_json()["result"]
        self.assertIn("URGENT", res["extracted_text"])
        self.assertEqual(res["image"]["format"], "PNG")
        self.assertIn(res["ocr"]["engine_used"], ("tesseract", "easyocr"))
        self.assertGreaterEqual(len(res["analyses"]), 1)
        self.assertFalse(res["url_opened"])

    def test_ocr_status_endpoint_is_honest(self):
        status = self.client.get("/api/ocr/status?refresh=1").get_json()
        ocr = status["ocr"]
        self.assertEqual(ocr["available"], bool(ocr["tesseract"]["available"] or ocr["easyocr"]["installed"]))
        self.assertEqual(ocr["easyocr"]["ready"], bool(ocr["easyocr"]["installed"] and ocr["easyocr"]["state"] == "ready"))
        self.assertEqual(status["qr"]["available"], bool(status["qr"]["backends"]))
        self.assertTrue(status["qr"]["backends"])


if __name__ == "__main__":
    unittest.main()
