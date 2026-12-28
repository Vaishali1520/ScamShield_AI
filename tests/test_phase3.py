"""Automated tests for Phase 3: Screenshot OCR and QR code detection.

Run:  python -m unittest discover -s tests -v

Two kinds of tests live here:
  * API / plumbing tests use FakeClassifier (from test_app.py) instead of the real
    Hugging Face Phase 2 models, so they are fast and work offline. OCR is mocked
    where the test only checks how the app handles its result or its failure.
  * Engine tests run the REAL QR decoders (OpenCV / pyzbar) and the REAL Tesseract
    OCR on the safe sample images in tests/assets. They are skipped honestly when
    the engine (or its Hindi language data) is not installed on this computer.
EasyOCR model tests are in tests/test_live_phase3.py (they need the downloaded models).
"""
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image

from test_app import (Base, MSG_FRAUD, MSG_OK, MSG_SPAM, URL_OK, URL_PHISH, gif_bytes)

import content_analyzer
import image_processor
import model_loader
import ocr_engine
import qr_detector

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

QR_AVAILABLE = qr_detector.qr_status()["available"]
TESSERACT_INFO = ocr_engine.tesseract_info()
TESSERACT_AVAILABLE = TESSERACT_INFO["available"]
TESSERACT_LANGUAGES = TESSERACT_INFO["languages"]

QR_URL_CONTENT = "https://login-verify.example.com/account"
QR_TEXT_CONTENT = "Your OTP is 123456. Do not share it with anyone."


def asset(name):
    with open(os.path.join(ASSETS, name), "rb") as fh:
        return fh.read()


def asset_size(name):
    with Image.open(os.path.join(ASSETS, name)) as img:
        return img.size


class Phase3Base(Base):
    def post_image(self, url, data, filename="shot.png", extra=None, headers=None):
        form = {"image": (io.BytesIO(data), filename)}
        if extra:
            form.update(extra)
        return self.client.post(url, data=form, headers=self.h if headers is None else headers,
                                content_type="multipart/form-data")


# ---------------------------------------------------------------------------
# Automatic content analysis (no Flask, fakes stand in for the Phase 2 models)
# ---------------------------------------------------------------------------
class ContentAnalyzerTests(Base):
    def test_classify_content(self):
        self.assertEqual(content_analyzer.classify_content("https://example.com/a"), "url")
        self.assertEqual(content_analyzer.classify_content("  http://example.com  "), "url")
        self.assertEqual(content_analyzer.classify_content("www.example.com/page"), "url")
        self.assertEqual(content_analyzer.classify_content("Visit https://example.com now"), "text")
        self.assertEqual(content_analyzer.classify_content("Your OTP is 123456"), "text")
        self.assertEqual(content_analyzer.classify_content(""), "text")

    def test_extract_urls_strips_trailing_punctuation(self):
        text = "Pay at https://a.example.com/x, or http://b.example.com/y. Call now!"
        self.assertEqual(content_analyzer.extract_urls(text),
                         ["https://a.example.com/x", "http://b.example.com/y"])
        self.assertEqual(content_analyzer.extract_urls("no links here"), [])

    def test_text_containing_a_link_runs_both_models_separately(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_OK)
        text = "Please verify at https://example.org/login, thank you."
        analyses = content_analyzer.analyze_extracted_text(text)
        self.assertEqual([a["content_type"] for a in analyses], ["text", "url"])
        self.assertEqual(analyses[0]["content"], text)
        self.assertEqual(analyses[1]["content"], "https://example.org/login")
        self.assertEqual((analyses[0]["analyzed"], analyses[1]["analyzed"]), (True, True))
        self.assertEqual((msg.calls, url.calls), (1, 1))

    def test_url_only_text_uses_only_the_url_model(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        analyses = content_analyzer.analyze_extracted_text("https://example.org/login")
        self.assertEqual([a["content_type"] for a in analyses], ["url"])
        self.assertEqual((msg.calls, url.calls), (0, 1))
        self.assertFalse(analyses[0]["url_opened"])

    def test_empty_text_is_not_analysed_and_nothing_is_invented(self):
        msg = self.inject("message", MSG_FRAUD)
        analyses = content_analyzer.analyze_extracted_text("   ")
        self.assertEqual(len(analyses), 1)
        self.assertEqual((analyses[0]["analyzed"], analyses[0]["verdict"]), (False, "not_analyzed"))
        self.assertTrue(analyses[0]["reasons"])
        self.assertEqual(msg.calls, 0)

    def test_qr_items_are_analysed_by_kind(self):
        msg = self.inject("message", MSG_OK)
        url = self.inject("url", URL_OK)
        analyses = content_analyzer.analyze_qr_items([
            {"content": "https://example.org/hello"},
            {"content": "Hello there, see you at 5pm"},
        ])
        self.assertEqual([a["content_type"] for a in analyses], ["url", "text"])
        self.assertEqual((url.calls, msg.calls), (1, 1))

    def test_aggregate_uses_the_most_serious_result_as_overall(self):
        self.inject("message", MSG_SPAM)      # suspicious, 0.70
        self.inject("url", URL_PHISH)          # scam, 0.88
        analyses = [content_analyzer.analyze_text_content("Your parcel is on hold, pay a small fee"),
                    content_analyzer.analyze_url_content(QR_URL_CONTENT)]
        res = content_analyzer.aggregate(analyses, extracted_text="a\nb", notice="my notice", scan_kind="qr")
        self.assertEqual((res["verdict"], res["label"]), ("scam", "Potential Scam"))
        self.assertEqual(res["primary_index"], 1)
        self.assertEqual((res["model_prediction"], res["confidence"]), ("phishing", 0.88))
        self.assertEqual(res["domain"], "login-verify.example.com")
        self.assertFalse(res["url_opened"])
        self.assertTrue(any("2 separate analyses" in n for n in res["notes"]))
        self.assertEqual((res["extracted_text"], res["notice"], res["scan_kind"]), ("a\nb", "my notice", "qr"))

    def test_aggregate_with_text_as_primary_keeps_link_safety_flag(self):
        self.inject("url", URL_OK)             # safe, 0.97
        self.inject("message", MSG_FRAUD)      # scam, 0.91
        analyses = [content_analyzer.analyze_url_content("https://example.org/"),
                    content_analyzer.analyze_text_content("URGENT: share your OTP now")]
        res = content_analyzer.aggregate(analyses, notice="n")
        self.assertEqual(res["primary_index"], 1)
        self.assertEqual((res["verdict"], res["model_prediction"], res["confidence"]), ("scam", "fraud", 0.91))
        self.assertFalse(res["url_opened"])    # a link was classified, but never opened
        self.assertNotIn("domain", res)        # the domain stays on the URL analysis card

    def test_not_analysed_result(self):
        res = content_analyzer.not_analysed_result("No readable QR code found", ["none found"], notice="n", scan_kind="qr")
        self.assertEqual((res["verdict"], res["is_demo"], res["analyses"]), ("not_analyzed", False, []))
        self.assertEqual(res["reasons"], ["none found"])
        self.assertEqual(res["label"], "No readable QR code found")

    def test_minimal_storage_never_keeps_extracted_content(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_PHISH)
        secret = "864209"
        text = f"URGENT: Your OTP is {secret}. Verify at https://login.example.org/verify?token=SECRETTOKEN"
        result = content_analyzer.aggregate(
            content_analyzer.analyze_extracted_text(text), extracted_text=text, notice="n",
            scan_kind="screenshot",
            ocr={"engine_used": "tesseract", "languages_used": ["eng", "hin"], "languages_missing": [],
                 "attempts": [{"engine": "tesseract", "ok": True, "message": "x"}], "notes": ["private note"]})
        stored = content_analyzer.minimal_storage(result)
        blob = json.dumps(stored)
        self.assertNotIn(secret, blob)
        self.assertNotIn("SECRETTOKEN", blob)
        self.assertNotIn("/verify", blob)
        self.assertNotIn("URGENT", blob)
        self.assertNotIn("extracted_text", stored)
        self.assertNotIn('"content"', blob)
        self.assertNotIn("private note", blob)
        self.assertFalse(stored["url_opened"])
        self.assertEqual(stored["ocr"], {"engine_used": "tesseract", "languages_used": ["eng", "hin"],
                                         "languages_missing": []})
        self.assertEqual([a.get("domain") for a in stored["analyses"] if a["content_type"] == "url"],
                         ["login.example.org"])


# ---------------------------------------------------------------------------
# Screenshot API (OCR mocked: these tests check the app plumbing)
# ---------------------------------------------------------------------------
FAKE_OCR = {
    "engine": "tesseract",
    "text": "URGENT: Your bank account will be blocked. Update KYC at https://kyc-update.example.com/verify",
    "languages_used": ["eng", "hin"], "languages_missing": [],
    "preprocessing": ["loaded 940x330 RGB image", "converted to grayscale"],
    "variant_used": "processed_gray", "ocr_confidence": 0.93, "notes": [],
}


def ocr_result(**overrides):
    data = dict(FAKE_OCR)
    data.update(overrides)
    engine = data.get("engine", "tesseract")
    data.update({"engine_requested": "auto", "engine_used": engine, "available": True,
                 "attempts": [{"engine": engine, "ok": True, "message": f"{engine.capitalize()} extracted the text."}]})
    return data


class ScreenshotApiTests(Phase3Base):
    EXTRACT = "/api/ocr/extract"
    SCAN = "/api/scan/screenshot"

    def test_status_endpoint_reports_each_engine_honestly(self):
        d = self.client.get("/api/ocr/status").get_json()
        self.assertEqual(set(d), {"ocr", "qr"})
        self.assertTrue({"tesseract", "easyocr", "opencv", "available", "languages_requested", "message"} <= set(d["ocr"]))
        self.assertTrue({"opencv", "pyzbar", "available", "backends", "message"} <= set(d["qr"]))
        self.assertEqual(d["ocr"]["available"], bool(d["ocr"]["tesseract"]["available"] or d["ocr"]["easyocr"]["installed"]))
        self.assertEqual(d["qr"]["available"], bool(d["qr"]["opencv"]["available"] or d["qr"]["pyzbar"]["available"]))

    def test_extract_returns_text_and_saves_nothing(self):
        with mock.patch("ocr_engine.extract_text", return_value=ocr_result()) as m:
            r = self.post_image(self.EXTRACT, asset("screenshot_en.png"), "shot.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d["ok"])
        self.assertIn("URGENT", d["text"])
        self.assertEqual(d["text"], FAKE_OCR["text"])
        self.assertEqual(d["ocr"]["engine_used"], "tesseract")
        self.assertEqual(d["ocr"]["languages_used"], ["eng", "hin"])
        self.assertEqual(d["ocr"]["ocr_confidence"], 0.93)
        self.assertEqual(d["ocr"]["attempts"][0]["ok"], True)
        self.assertEqual(d["image"]["format"], "PNG")
        self.assertEqual((d["image"]["width"], d["image"]["height"]), asset_size("screenshot_en.png"))
        self.assertEqual(self.raw_rows(), [])           # step 1 is never saved to history
        m.assert_called_once()

    def test_engine_choice_is_forwarded(self):
        easy = ocr_result(engine="easyocr", languages_used=["en", "hi"], ocr_confidence=0.71,
                          notes=["EasyOCR ran but found no readable text in the image."])
        with mock.patch("ocr_engine.extract_text", return_value=easy) as m:
            r = self.post_image(self.EXTRACT, asset("screenshot_en.jpg"), "shot.jpg", extra={"engine": "easyocr"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(m.call_args.kwargs.get("engine"), "easyocr")
        d = r.get_json()
        self.assertEqual(d["ocr"]["engine_used"], "easyocr")
        self.assertEqual(d["ocr"]["languages_used"], ["en", "hi"])
        self.assertEqual(d["image"]["format"], "JPEG")

    def test_ocr_unavailable_returns_503_with_status_and_no_row(self):
        attempts = [{"engine": "tesseract", "ok": False, "message": "Tesseract OCR is not installed."},
                    {"engine": "easyocr", "ok": False, "message": "EasyOCR is not installed."}]
        err = ocr_engine.OcrUnavailable("OCR is not available on this computer.", attempts=attempts)
        with mock.patch("ocr_engine.extract_text", side_effect=err):
            r = self.post_image(self.EXTRACT, asset("screenshot_en.png"), "shot.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(d["ok"])
        self.assertIn("not available", d["error"])
        self.assertIn("ocr_status", d)
        self.assertEqual(d["attempts"], attempts)
        self.assertEqual(self.raw_rows(), [])

    def test_invalid_image_is_rejected_before_ocr_runs(self):
        cases = ((b"not an image", "x.png"), (b"", "x.png"), (gif_bytes(), "x.gif"))
        with mock.patch("ocr_engine.extract_text", return_value=ocr_result()) as m:
            for payload, name in cases:
                r = self.post_image(self.EXTRACT, payload, name)
                self.assertEqual(r.status_code, 400, name)
                r = self.post_image(self.SCAN, payload, name)
                self.assertEqual(r.status_code, 400, name)
        m.assert_not_called()

    def test_reviewed_text_with_link_runs_both_models_separately(self):
        msg = self.inject("message", MSG_FRAUD)       # 0.91 scam
        url = self.inject("url", URL_PHISH)            # 0.88 scam
        secret = "864209"
        text = f"URGENT: Your OTP is {secret}. Update KYC now at https://kyc-update.example.com/verify?token=SECRET123"
        r = self.post_json(self.SCAN, {"text": text})
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual(res["scan_kind"], "screenshot")
        self.assertEqual(res["extracted_text"], text)
        self.assertIsNone(res["ocr"])
        self.assertEqual(res["notice"], content_analyzer.SCREENSHOT_NOTICE)
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["text", "url"])
        text_item, url_item = res["analyses"]
        self.assertEqual(text_item["content"], text)
        self.assertEqual((text_item["verdict"], text_item["model_prediction"], text_item["confidence"]),
                         ("scam", "fraud", 0.91))
        self.assertEqual(url_item["content"], "https://kyc-update.example.com/verify?token=SECRET123")
        self.assertEqual((url_item["model_prediction"], url_item["confidence"]), ("phishing", 0.88))
        self.assertEqual(url_item["domain"], "kyc-update.example.com")
        self.assertFalse(url_item["url_opened"])
        self.assertTrue(text_item["analyzed"] and url_item["analyzed"])
        self.assertEqual((msg.calls, url.calls), (1, 1))
        self.assertEqual(res["primary_index"], 0)
        self.assertEqual((res["verdict"], res["model_prediction"], res["confidence"]), ("scam", "fraud", 0.91))
        self.assertFalse(res["url_opened"])

        row = self.raw_rows()[0]
        self.assertEqual((row["scan_type"], row["verdict"], row["model_prediction"], row["confidence"], row["is_demo"]),
                         ("screenshot", "scam", "fraud", 0.91, 0))
        self.assertTrue(row["input_text"].startswith("Screenshot OCR text ("))
        blob = json.dumps(dict(row), ensure_ascii=False)
        for private in (secret, "SECRET123", "/verify", "URGENT"):
            self.assertNotIn(private, blob)

    def test_url_only_reviewed_text_uses_only_the_url_model(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        r = self.post_json(self.SCAN, {"text": QR_URL_CONTENT})
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["url"])
        self.assertEqual((msg.calls, url.calls), (0, 1))
        self.assertEqual((res["verdict"], res["model_prediction"], res["confidence"]), ("scam", "phishing", 0.88))
        self.assertEqual(res["domain"], "login-verify.example.com")
        self.assertFalse(res["url_opened"])

    def test_reviewed_text_validation(self):
        self.inject("message", MSG_OK)
        self.inject("url", URL_OK)
        for bad in ({"text": ""}, {"text": "   "}, {"text": "hi"}, {"text": "x" * 6000}, {}):
            r = self.post_json(self.SCAN, bad)
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(self.raw_rows(), [])

    def test_one_step_multipart_runs_ocr_then_the_models(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        with mock.patch("ocr_engine.extract_text", return_value=ocr_result()) as m:
            r = self.post_image(self.SCAN, asset("screenshot_en.png"), "shot.png", extra={"engine": "auto"})
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual(res["scan_kind"], "screenshot")
        self.assertEqual(res["ocr"]["engine_used"], "tesseract")
        self.assertEqual(res["ocr"]["languages_used"], ["eng", "hin"])
        self.assertEqual(res["image"]["format"], "PNG")
        self.assertIn("URGENT", res["extracted_text"])
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["text", "url"])
        self.assertEqual((msg.calls, url.calls), (1, 1))
        self.assertEqual(m.call_args.kwargs.get("engine"), "auto")
        self.assertEqual(len(self.raw_rows()), 1)

    def test_one_step_multipart_with_no_readable_text_is_reported_not_invented(self):
        self.inject("message", MSG_FRAUD)
        self.inject("url", URL_OK)
        empty = ocr_result(text="", notes=["Tesseract ran but found no readable text in the image."])
        with mock.patch("ocr_engine.extract_text", return_value=empty):
            r = self.post_image(self.SCAN, asset("no_qr.png"), "blank.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 400)
        self.assertFalse(d["ok"])
        self.assertIn("No readable text", d["error"])
        self.assertEqual(self.raw_rows(), [])

    def test_one_step_multipart_with_ocr_unavailable_returns_503(self):
        with mock.patch("ocr_engine.extract_text",
                        side_effect=ocr_engine.OcrUnavailable("OCR is not available on this computer.", attempts=[])):
            r = self.post_image(self.SCAN, asset("screenshot_en.png"), "shot.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertIn("ocr_status", d)
        self.assertEqual(self.raw_rows(), [])

    def test_model_unavailable_is_reported_and_nothing_is_saved(self):
        model_loader.load_now("message")              # nonexistent test model -> error state
        r = self.post_json(self.SCAN, {"text": "URGENT: share your OTP now"})
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(d["ok"])
        self.assertEqual(d["model_state"], "error")
        self.assertNotIn("result", d)
        self.assertEqual(self.raw_rows(), [])


# ---------------------------------------------------------------------------
# QR API with the REAL QR decoders on the safe sample images
# ---------------------------------------------------------------------------
@unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
class QrApiTests(Phase3Base):
    SCAN = "/api/scan/qr"

    def test_qr_with_url_uses_only_the_url_model_and_never_opens_it(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        r = self.post_image(self.SCAN, asset("qr_url.png"), "qr.png")
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual(res["scan_kind"], "qr")
        self.assertEqual((res["qr"]["found"], res["qr"]["count"]), (True, 1))
        self.assertTrue(res["qr"]["backends_used"])
        self.assertTrue(set(res["qr"]["backends_used"]) <= set(res["qr"]["backends_available"]))
        self.assertEqual(len(res["qr_items"]), 1)
        self.assertEqual(res["qr_items"][0]["content"], QR_URL_CONTENT)
        self.assertEqual(res["qr_items"][0]["kind"], "url")
        item = res["analyses"][0]
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["url"])
        self.assertEqual(item["content"], QR_URL_CONTENT)
        self.assertEqual((item["model_prediction"], item["verdict"], item["confidence"]), ("phishing", "scam", 0.88))
        self.assertEqual(item["domain"], "login-verify.example.com")
        self.assertFalse(item["url_opened"])
        self.assertEqual((msg.calls, url.calls), (0, 1))
        self.assertEqual((res["verdict"], res["model_prediction"], res["domain"], res["url_opened"]),
                         ("scam", "phishing", "login-verify.example.com", False))
        self.assertEqual(res["notice"], content_analyzer.QR_NOTICE)
        self.assertIn("No link was opened", res["notice"])

        row = self.raw_rows()[0]
        self.assertEqual((row["scan_type"], row["verdict"], row["input_text"]),
                         ("qr", "scam", "QR link: login-verify.example.com"))
        blob = json.dumps(dict(row))
        self.assertNotIn("/account", blob)               # only the domain is stored

    def test_qr_with_normal_text_uses_only_the_message_model(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        r = self.post_image(self.SCAN, asset("qr_text.png"), "qr.png")
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual(res["qr_items"][0]["content"], QR_TEXT_CONTENT)
        self.assertEqual(res["qr_items"][0]["kind"], "text")
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["text"])
        self.assertEqual(res["analyses"][0]["content"], QR_TEXT_CONTENT)
        self.assertEqual((msg.calls, url.calls), (1, 0))
        self.assertEqual((res["verdict"], res["model_prediction"], res["confidence"]), ("scam", "fraud", 0.91))

        row = self.raw_rows()[0]
        self.assertEqual(row["input_text"], f"QR text ({len(QR_TEXT_CONTENT)} characters)")
        blob = json.dumps(dict(row))
        self.assertNotIn("123456", blob)
        self.assertNotIn(QR_TEXT_CONTENT, blob)

    def test_second_backend_alone_also_decodes(self):
        # Both installed decoders must decode on their own (not just the first one).
        for backend in ("opencv", "pyzbar"):
            if backend not in qr_detector.qr_status()["backends"]:
                continue
            with mock.patch.object(qr_detector, "qr_status", return_value={
                    "available": True, "backends": [backend],
                    "opencv": {"available": backend == "opencv"}, "pyzbar": {"available": backend == "pyzbar"},
                    "message": "test"}):
                out = qr_detector.detect_qr(image_processor.load_image(asset("qr_url.png")))
            self.assertEqual([i["content"] for i in out["items"]], [QR_URL_CONTENT], backend)
            self.assertEqual(out["items"][0]["found_by"], [backend])

    def test_two_qr_codes_are_analysed_separately(self):
        msg = self.inject("message", MSG_SPAM)         # suspicious, 0.70
        url = self.inject("url", URL_PHISH)             # scam, 0.88
        r = self.post_image(self.SCAN, asset("qr_multi.png"), "multi.png")
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual(res["qr"]["count"], 2)
        self.assertEqual(len(res["qr_items"]), 2)
        self.assertEqual({i["content"] for i in res["qr_items"]}, {QR_URL_CONTENT, QR_TEXT_CONTENT})
        self.assertEqual({i["kind"] for i in res["qr_items"]}, {"url", "text"})
        self.assertEqual((msg.calls, url.calls), (1, 1))

        types = [a["content_type"] for a in res["analyses"]]
        self.assertEqual(len(types), 2)
        self.assertEqual(set(types), {"text", "url"})
        url_index = types.index("url")
        url_item = res["analyses"][url_index]
        text_item = res["analyses"][1 - url_index]
        self.assertEqual((url_item["model_prediction"], url_item["verdict"], url_item["confidence"]),
                         ("phishing", "scam", 0.88))
        self.assertEqual((text_item["model_prediction"], text_item["verdict"], text_item["confidence"]),
                         ("spam", "suspicious", 0.70))
        self.assertEqual((res["verdict"], res["primary_index"]), ("scam", url_index))
        self.assertEqual((res["model_prediction"], res["confidence"]), ("phishing", 0.88))
        self.assertEqual((res["domain"], res["url_opened"]), ("login-verify.example.com", False))
        self.assertTrue(any("2 separate analyses" in n for n in res["notes"]))
        self.assertEqual(res["extracted_text"], "\n".join(i["content"] for i in res["qr_items"]))

        row = self.raw_rows()[0]
        self.assertIn("login-verify.example.com", row["input_text"])
        self.assertIn("QR content:", row["input_text"])
        blob = json.dumps(dict(row))
        self.assertNotIn("123456", blob)
        self.assertNotIn("/account", blob)

    def test_image_without_qr_code_is_reported_honestly(self):
        msg = self.inject("message", MSG_FRAUD)
        url = self.inject("url", URL_PHISH)
        r = self.post_image(self.SCAN, asset("no_qr.png"), "noqr.png")
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual((res["qr"]["found"], res["qr"]["count"]), (False, 0))
        self.assertNotIn("qr_items", res)
        self.assertEqual(res["analyses"], [])
        self.assertEqual((res["verdict"], res["label"]), ("not_analyzed", "No readable QR code found"))
        self.assertTrue(res["reasons"])
        self.assertIn("No readable QR code was found", res["reasons"][0])
        self.assertEqual((msg.calls, url.calls), (0, 0))
        row = self.raw_rows()[0]
        self.assertEqual((row["scan_type"], row["verdict"], row["is_demo"]), ("qr", "not_analyzed", 0))

    def test_invalid_and_oversized_images_are_rejected(self):
        with mock.patch("qr_detector.detect_qr", wraps=qr_detector.detect_qr) as m:
            for payload, name in ((b"not an image", "x.png"), (b"", "x.png"), (gif_bytes(), "x.gif")):
                r = self.post_image(self.SCAN, payload, name)
                self.assertEqual(r.status_code, 400, name)
        m.assert_not_called()
        big = b"\x00" * (5 * 1024 * 1024 + 10)
        r = self.post_image(self.SCAN, big, "big.png")
        self.assertEqual(r.status_code, 400)
        self.assertIn("too large", r.get_json()["error"])
        self.assertEqual(self.raw_rows(), [])

    def test_csrf_is_required(self):
        r = self.post_image(self.SCAN, asset("qr_url.png"), "qr.png", headers={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.raw_rows(), [])


# ---------------------------------------------------------------------------
# QR API failure plumbing (decoder mocked, so this also runs without decoders)
# ---------------------------------------------------------------------------
class QrApiPlumbingTests(Phase3Base):
    SCAN = "/api/scan/qr"

    def test_mocked_qr_with_link_and_text_is_analysed_separately(self):
        msg = self.inject("message", MSG_SPAM)
        url = self.inject("url", URL_PHISH)
        detected = {
            "found": True, "count": 2, "backends_available": ["opencv"], "backends_used": ["opencv"], "notes": [],
            "variants_tried": [],
            "items": [{"content": "Your parcel is on hold, pay a small fee", "found_by": ["opencv"]},
                      {"content": QR_URL_CONTENT, "found_by": ["opencv"]}],
        }
        with mock.patch("qr_detector.detect_qr", return_value=detected):
            r = self.post_image(self.SCAN, asset("no_qr.png"), "qr.png")
        self.assertEqual(r.status_code, 200)
        res = r.get_json()["result"]
        self.assertEqual([a["content_type"] for a in res["analyses"]], ["text", "url"])
        self.assertEqual((msg.calls, url.calls), (1, 1))
        self.assertEqual((res["verdict"], res["model_prediction"], res["confidence"], res["primary_index"]),
                         ("scam", "phishing", 0.88, 1))
        self.assertEqual([i["kind"] for i in res["qr_items"]], ["text", "url"])
        self.assertEqual(res["qr_items"][1]["content"], QR_URL_CONTENT)
        self.assertFalse(res["url_opened"])

    def test_no_decoder_available_returns_503_with_status_and_no_row(self):
        err = qr_detector.QrUnavailable("No QR decoder is available.")
        with mock.patch("qr_detector.detect_qr", side_effect=err):
            r = self.post_image(self.SCAN, asset("no_qr.png"), "x.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertFalse(d["ok"])
        self.assertIn("No QR decoder", d["error"])
        self.assertIn("qr_status", d)
        self.assertEqual(self.raw_rows(), [])

    def test_url_model_unavailable_returns_503_and_saves_nothing(self):
        model_loader.load_now("url")                  # nonexistent test model -> error state
        detected = {"found": True, "count": 1, "backends_available": ["opencv"], "backends_used": ["opencv"],
                    "notes": [], "variants_tried": [],
                    "items": [{"content": QR_URL_CONTENT, "found_by": ["opencv"]}]}
        with mock.patch("qr_detector.detect_qr", return_value=detected):
            r = self.post_image(self.SCAN, asset("no_qr.png"), "x.png")
        d = r.get_json()
        self.assertEqual(r.status_code, 503)
        self.assertEqual(d["model_state"], "error")
        self.assertNotIn("result", d)
        self.assertEqual(self.raw_rows(), [])


# ---------------------------------------------------------------------------
# OCR engine selection logic (engines mocked)
# ---------------------------------------------------------------------------
class OcrEngineUnitTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (20, 20), "white")

    def test_unknown_engine_is_rejected(self):
        with self.assertRaises(ocr_engine.OcrUnavailable) as ctx:
            ocr_engine.extract_text(self.image, engine="magic")
        self.assertIn("Unknown OCR engine", str(ctx.exception))

    def test_auto_prefers_tesseract(self):
        tess = {"engine": "tesseract", "text": "Hello from Tesseract", "languages_used": ["eng", "hin"],
                "languages_missing": [], "preprocessing": [], "variant_used": "processed_gray",
                "ocr_confidence": 0.9, "notes": []}
        with mock.patch.object(ocr_engine, "extract_tesseract", return_value=tess) as t, \
                mock.patch.object(ocr_engine, "extract_easyocr") as e:
            out = ocr_engine.extract_text(self.image, engine="auto")
        t.assert_called_once()
        e.assert_not_called()
        self.assertEqual((out["engine_used"], out["engine_requested"], out["available"]), ("tesseract", "auto", True))
        self.assertEqual(out["text"], "Hello from Tesseract")
        self.assertEqual([a["ok"] for a in out["attempts"]], [True])

    def test_auto_falls_back_to_easyocr_and_reports_the_failed_attempt(self):
        easy = {"engine": "easyocr", "text": "EasyOCR text here", "languages_used": ["en", "hi"],
                "languages_missing": [], "preprocessing": [], "variant_used": "processed_gray",
                "ocr_confidence": 0.7, "notes": []}
        with mock.patch.object(ocr_engine, "extract_tesseract",
                               side_effect=ocr_engine.EngineUnavailable("Tesseract is not installed.")), \
                mock.patch.object(ocr_engine, "extract_easyocr", return_value=easy):
            out = ocr_engine.extract_text(self.image, engine="auto")
        self.assertEqual((out["engine_used"], out["text"]), ("easyocr", "EasyOCR text here"))
        self.assertEqual(out["attempts"][0], {"engine": "tesseract", "ok": False,
                                              "message": "Tesseract is not installed."})
        self.assertEqual((out["attempts"][1]["engine"], out["attempts"][1]["ok"]), ("easyocr", True))
        self.assertTrue(any("Tesseract could not be used: Tesseract is not installed." in n for n in out["notes"]))

    def test_auto_tries_the_second_engine_when_the_first_finds_no_text(self):
        empty = {"engine": "tesseract", "text": "", "languages_used": ["eng"], "languages_missing": ["hin"],
                 "preprocessing": [], "variant_used": "processed_gray", "ocr_confidence": None,
                 "notes": ["Tesseract ran but found no readable text in the image."]}
        easy = {"engine": "easyocr", "text": "Recovered text", "languages_used": ["en", "hi"],
                "languages_missing": [], "preprocessing": [], "variant_used": "otsu_threshold",
                "ocr_confidence": 0.6, "notes": []}
        with mock.patch.object(ocr_engine, "extract_tesseract", return_value=dict(empty)), \
                mock.patch.object(ocr_engine, "extract_easyocr", return_value=easy):
            out = ocr_engine.extract_text(self.image, engine="auto")
        self.assertEqual((out["engine_used"], out["text"]), ("easyocr", "Recovered text"))
        self.assertEqual([(a["engine"], a["ok"]) for a in out["attempts"]], [("tesseract", True), ("easyocr", True)])

    def test_auto_returns_empty_result_from_preferred_engine_when_nothing_is_readable(self):
        empty = {"engine": "tesseract", "text": "", "languages_used": ["eng"], "languages_missing": [],
                 "preprocessing": [], "variant_used": "processed_gray", "ocr_confidence": None,
                 "notes": ["Tesseract ran but found no readable text in the image."]}
        easy_empty = dict(empty, engine="easyocr")
        with mock.patch.object(ocr_engine, "extract_tesseract", return_value=dict(empty)), \
                mock.patch.object(ocr_engine, "extract_easyocr", return_value=easy_empty):
            out = ocr_engine.extract_text(self.image, engine="auto")
        self.assertEqual((out["engine_used"], out["text"]), ("tesseract", ""))
        self.assertEqual([a["engine"] for a in out["attempts"]], ["tesseract", "easyocr"])

    def test_no_engine_available_raises_with_all_attempts(self):
        with mock.patch.object(ocr_engine, "extract_tesseract",
                               side_effect=ocr_engine.EngineUnavailable("Tesseract is not installed.")), \
                mock.patch.object(ocr_engine, "extract_easyocr",
                                  side_effect=ocr_engine.EngineUnavailable("EasyOCR is not installed.")):
            with self.assertRaises(ocr_engine.OcrUnavailable) as ctx:
                ocr_engine.extract_text(self.image, engine="auto")
        err = ctx.exception
        self.assertIn("OCR is not available", str(err))
        self.assertIn("Tesseract is not installed.", str(err))
        self.assertIn("EasyOCR is not installed.", str(err))
        self.assertEqual([a["engine"] for a in err.attempts], ["tesseract", "easyocr"])
        self.assertFalse(any(a["ok"] for a in err.attempts))

    def test_forcing_an_engine_never_tries_the_other_one(self):
        with mock.patch.object(ocr_engine, "extract_tesseract",
                               side_effect=ocr_engine.EngineUnavailable("Tesseract is not installed.")), \
                mock.patch.object(ocr_engine, "extract_easyocr") as e:
            with self.assertRaises(ocr_engine.OcrUnavailable) as ctx:
                ocr_engine.extract_text(self.image, engine="tesseract")
        e.assert_not_called()
        self.assertEqual([a["engine"] for a in ctx.exception.attempts], ["tesseract"])

    def test_text_cleanup(self):
        raw = "  Hello   world \r\n\r\n\r\n  second  line \n \n"
        self.assertEqual(ocr_engine._clean_text(raw), "Hello world\n\nsecond line")
        self.assertEqual(ocr_engine._clean_text(""), "")
        self.assertEqual(ocr_engine._clean_text("   \n  \n"), "")
        self.assertEqual(ocr_engine._meaningful_count("ab12 \u092c\u0948\u0902\u0915!"), 8)

    def test_easyocr_line_grouping_orders_text_and_confidence(self):
        detections = [
            ([[10, 60], [200, 60], [200, 80], [10, 80]], "second line", 0.80),
            ([[10, 10], [100, 10], [100, 30], [10, 30]], "first", 0.90),
            ([[110, 10], [200, 10], [200, 30], [110, 30]], "line", 0.70),
        ]
        text, conf = ocr_engine._group_easyocr_lines(detections)
        self.assertEqual(text, "first line\nsecond line")
        self.assertAlmostEqual(conf, 0.8, places=3)
        self.assertEqual(ocr_engine._group_easyocr_lines([]), ("", None))

    def test_easyocr_reader_is_used_and_provenance_reported(self):
        class FakeReader:
            def __init__(self):
                self.calls = 0

            def readtext(self, image, detail=1, paragraph=False, batch_size=1):
                self.calls += 1
                return [([[10, 10], [200, 10], [200, 30], [10, 30]], "Hello EasyOCR", 0.88)]

        reader = FakeReader()
        image = image_processor.load_image(asset("screenshot_en.png"))
        with mock.patch.object(ocr_engine, "_init_easyocr", return_value=(reader, ["en", "hi"], [])):
            out = ocr_engine.extract_easyocr(image)
        self.assertEqual((out["engine"], out["text"]), ("easyocr", "Hello EasyOCR"))
        self.assertEqual((out["languages_used"], out["languages_missing"]), (["en", "hi"], []))
        self.assertAlmostEqual(out["ocr_confidence"], 0.88)
        self.assertTrue(out["preprocessing"])
        self.assertEqual(out["notes"], [])
        self.assertEqual(reader.calls, 1)             # enough text found, fallback variant not needed

        with mock.patch.object(ocr_engine, "_init_easyocr", return_value=(FakeReader(), ["en"], ["hi"])):
            out = ocr_engine.extract_easyocr(image)
        self.assertEqual((out["languages_used"], out["languages_missing"]), (["en"], ["hi"]))
        self.assertTrue(any("Hindi" in n and "could not load" in n for n in out["notes"]))

    def test_easyocr_status_and_friendly_errors(self):
        info = ocr_engine.easyocr_info()
        self.assertIn("message", info)
        self.assertEqual(info["ready"], info["installed"] and info["state"] == "ready")
        if not info["installed"]:
            self.assertEqual(info["state"], "not_installed")
            self.assertFalse(info["ready"])
        net = ocr_engine._friendly_easyocr_error(RuntimeError("Downloading detection model failed: connection timed out"))
        self.assertIn("internet", net.lower())
        other = ocr_engine._friendly_easyocr_error(ValueError("unexpected failure"))
        self.assertIn("ValueError", other)
        self.assertIn("EASYOCR_SETUP", other)


# ---------------------------------------------------------------------------
# Image loading / OpenCV preprocessing
# ---------------------------------------------------------------------------
class ImageProcessorTests(unittest.TestCase):
    def test_load_supported_formats(self):
        for name in ("screenshot_en.png", "screenshot_en.jpg", "screenshot_mixed.webp"):
            image = image_processor.load_image(asset(name))
            self.assertEqual(image.mode, "RGB", name)
            self.assertGreater(image.width, 100, name)
            self.assertGreater(image.height, 100, name)

    def test_invalid_bytes_raise_value_error(self):
        for bad in (b"this is not an image", b"", b"\x89PNG\r\n\x1a\n broken"):
            with self.assertRaises(ValueError):
                image_processor.load_image(bad)

    def test_transparent_png_is_flattened_onto_white(self):
        buf = io.BytesIO()
        Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(buf, "PNG")
        image = image_processor.load_image(buf.getvalue())
        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.getpixel((5, 5)), (255, 255, 255))

    def test_preprocess_for_ocr_builds_variants_and_reports_steps(self):
        image = image_processor.load_image(asset("screenshot_en.png"))
        pre = image_processor.preprocess_for_ocr(image)
        names = [n for n, _ in pre["variants"]]
        self.assertEqual(names[0], "processed_gray")
        self.assertTrue(pre["steps"])
        if image_processor.opencv_available():
            self.assertIn("adaptive_threshold", names)
            self.assertIn("otsu_threshold", names)
            self.assertTrue(any("bilateral" in s for s in pre["steps"]))
            self.assertTrue(any("CLAHE" in s for s in pre["steps"]))
        else:
            self.assertIn("binary", names)
            self.assertTrue(any("OpenCV is not installed" in s for s in pre["steps"]))
            self.assertFalse(image_processor.opencv_status()["available"])

    def test_small_dark_screenshot_is_upscaled_and_inverted(self):
        image = Image.new("RGB", (120, 60), (12, 12, 12))
        pre = image_processor.preprocess_for_ocr(image)
        steps = " | ".join(pre["steps"])
        self.assertIn("inverted dark background", steps)
        self.assertIn("upscaled", steps)
        self.assertGreater(pre["variants"][0][1].width, 120)

    def test_prepare_qr_variants(self):
        image = image_processor.load_image(asset("qr_url.png"))
        variants = image_processor.prepare_qr_variants(image)
        names = [n for n, _ in variants]
        self.assertEqual(names[0], "original")
        self.assertGreaterEqual(len(variants), 2)
        if image_processor.opencv_available():
            self.assertIn("grayscale", names)
            self.assertIn("sharpened_otsu", names)

    def test_opencv_status_is_honest(self):
        status = image_processor.opencv_status()
        self.assertEqual(status["available"], image_processor.opencv_available())
        self.assertTrue(status["message"])
        if status["available"]:
            self.assertTrue(status["version"])


# ---------------------------------------------------------------------------
# QR detector unit tests + real decoding on the sample images
# ---------------------------------------------------------------------------
class QrDetectorUnitTests(unittest.TestCase):
    def test_status_shape_and_honesty(self):
        status = qr_detector.qr_status()
        self.assertTrue({"opencv", "pyzbar", "available", "backends", "message"} <= set(status))
        expected = [name for name in ("opencv", "pyzbar") if status[name]["available"]]
        self.assertEqual(status["backends"], expected)
        self.assertEqual(status["available"], bool(expected))
        for name in ("opencv", "pyzbar"):
            self.assertIn("message", status[name])
            self.assertIn("available", status[name])
        if not status["available"]:
            self.assertIn("No QR decoder is available", status["message"])

    def test_unavailable_decoders_raise_qr_unavailable(self):
        image = Image.new("RGB", (40, 40), "white")
        with mock.patch.object(qr_detector, "qr_status",
                               return_value={"available": False, "backends": [], "message": "No QR decoder is available."}):
            with self.assertRaises(qr_detector.QrUnavailable) as ctx:
                qr_detector.detect_qr(image)
        self.assertIn("No QR decoder", str(ctx.exception))


@unittest.skipUnless(QR_AVAILABLE, "no QR decoder (OpenCV or pyzbar) is installed on this computer")
class QrEngineTests(unittest.TestCase):
    def detect(self, name, **kwargs):
        return qr_detector.detect_qr(image_processor.load_image(asset(name)), **kwargs)

    def test_qr_with_url(self):
        out = self.detect("qr_url.png")
        self.assertTrue(out["found"])
        self.assertEqual(out["count"], 1)
        self.assertEqual([i["content"] for i in out["items"]], [QR_URL_CONTENT])
        self.assertTrue(out["items"][0]["found_by"])
        self.assertTrue(set(out["items"][0]["found_by"]) <= set(out["backends_available"]))
        self.assertEqual(out["notes"], [])

    def test_qr_with_text(self):
        out = self.detect("qr_text.png")
        self.assertTrue(out["found"])
        self.assertEqual([i["content"] for i in out["items"]], [QR_TEXT_CONTENT])

    def test_multiple_qr_codes(self):
        out = self.detect("qr_multi.png")
        self.assertEqual(out["count"], 2)
        self.assertEqual({i["content"] for i in out["items"]}, {QR_URL_CONTENT, QR_TEXT_CONTENT})
        self.assertEqual(out["notes"], [])

    def test_max_codes_limit_is_reported(self):
        out = self.detect("qr_multi.png", max_codes=1)
        self.assertEqual(out["count"], 1)
        self.assertTrue(any("only the first 1" in n for n in out["notes"]))

    def test_image_without_qr_code(self):
        out = self.detect("no_qr.png")
        self.assertFalse(out["found"])
        self.assertEqual((out["count"], out["items"], out["backends_used"]), (0, [], []))
        self.assertTrue(any("No readable QR code was found" in n for n in out["notes"]))


# ---------------------------------------------------------------------------
# REAL Tesseract OCR on the sample screenshots (skipped if Tesseract is missing)
# ---------------------------------------------------------------------------
@unittest.skipUnless(TESSERACT_AVAILABLE, "Tesseract OCR is not installed on this computer")
class TesseractEngineTests(unittest.TestCase):
    def extract(self, name):
        image = image_processor.load_image(asset(name))
        return ocr_engine.extract_text(image, engine="tesseract")

    def test_english_screenshot(self):
        out = self.extract("screenshot_en.png")
        self.assertEqual((out["engine_used"], out["engine_requested"]), ("tesseract", "tesseract"))
        self.assertIn("eng", out["languages_used"])
        self.assertIn("URGENT", out["text"])
        self.assertIn("KYC", out["text"])
        self.assertIn("example.com", out["text"])
        self.assertIsNotNone(out["ocr_confidence"])
        self.assertGreater(out["ocr_confidence"], 0.5)
        self.assertTrue(out["preprocessing"])
        self.assertEqual(out["variant_used"], "processed_gray")

    def test_english_jpg_screenshot(self):
        out = self.extract("screenshot_en.jpg")
        self.assertIn("URGENT", out["text"])
        self.assertIn("KYC", out["text"])

    @unittest.skipUnless("hin" in TESSERACT_LANGUAGES,
                         "Tesseract Hindi language data (hin.traineddata) is not installed")
    def test_hindi_screenshot(self):
        out = self.extract("screenshot_hi.png")
        self.assertEqual(out["languages_used"], ["eng", "hin"])
        self.assertEqual(out["languages_missing"], [])
        self.assertTrue(any("\u0900" <= ch <= "\u097F" for ch in out["text"]))
        self.assertIn("\u092c\u0948\u0902\u0915", out["text"])      # बैंक (bank)
        self.assertIn("\u0916\u093e\u0924\u093e", out["text"])      # खाता (account)
        self.assertNotIn("missing", " ".join(out["notes"]).lower())

    @unittest.skipUnless("hin" in TESSERACT_LANGUAGES,
                         "Tesseract Hindi language data (hin.traineddata) is not installed")
    def test_mixed_hindi_english_screenshot(self):
        out = self.extract("screenshot_mixed.png")
        self.assertEqual(out["languages_used"], ["eng", "hin"])
        self.assertEqual(out["languages_missing"], [])
        self.assertIn("KYC", out["text"])
        self.assertIn("URGENT", out["text"])
        self.assertIn("example.com", out["text"])
        self.assertTrue(any("\u0900" <= ch <= "\u097F" for ch in out["text"]))

    def test_missing_hindi_data_is_reported_not_hidden(self):
        info = dict(ocr_engine.tesseract_info())
        info["languages"] = ["eng", "osd"]            # simulate a Tesseract without hin.traineddata
        image = image_processor.load_image(asset("screenshot_en.png"))
        with mock.patch.object(ocr_engine, "tesseract_info", return_value=info):
            out = ocr_engine.extract_tesseract(image)
        self.assertEqual(out["languages_used"], ["eng"])
        self.assertEqual(out["languages_missing"], ["hin"])
        self.assertTrue(any("Hindi" in n and "missing" in n for n in out["notes"]))
        self.assertIn("URGENT", out["text"])

    def test_no_usable_language_data_raises_engine_unavailable(self):
        info = dict(ocr_engine.tesseract_info())
        info["languages"] = []
        image = image_processor.load_image(asset("screenshot_en.png"))
        with mock.patch.object(ocr_engine, "tesseract_info", return_value=info):
            with self.assertRaises(ocr_engine.EngineUnavailable) as ctx:
                ocr_engine.extract_tesseract(image)
        self.assertIn("language data it needs is missing", str(ctx.exception))

    def test_ocr_status_reflects_missing_hindi(self):
        info = dict(ocr_engine.tesseract_info())
        info["languages"] = ["eng"]
        with mock.patch.object(ocr_engine, "tesseract_info", return_value=info):
            status = ocr_engine.ocr_status()
        self.assertIn("missing Tesseract language data for Hindi", status["message"])
        self.assertEqual(status["languages_requested"], ["eng", "hin"])


# ---------------------------------------------------------------------------
# Page markup (Phase 3 UI hooks used by static/js/main.js)
# ---------------------------------------------------------------------------
class UiPageTests(Base):
    def test_screenshot_page_has_upload_preview_review_and_result_ui(self):
        html = self.client.get("/screenshot").get_data(as_text=True)
        for needle in ('class="dropzone"', 'accept="image/png,image/jpeg,image/webp"', 'id="file-input"',
                       'id="file-name"', 'id="preview"', 'id="preview-img"', 'id="engine-status"',
                       'id="ocr-engine"', 'id="extract-btn"', 'id="clear-btn"', 'id="ocr-review"',
                       'id="ocr-meta"', 'id="ocr-text"', 'id="scan-text-btn"', 'id="loading"', 'id="result-panel"',
                       'data-extract-endpoint="/api/ocr/extract"', 'data-scan-endpoint="/api/scan/screenshot"'):
            self.assertIn(needle, html, needle)

    def test_qr_page_has_upload_preview_and_scan_ui(self):
        html = self.client.get("/qr").get_data(as_text=True)
        for needle in ('class="dropzone"', 'accept="image/png,image/jpeg,image/webp"', 'id="file-input"',
                       'id="preview"', 'id="preview-img"', 'id="engine-status"', 'id="analyze-btn"',
                       'id="clear-btn"', 'id="loading"', 'id="result-panel"', 'id="result-image"',
                       'id="result-analyses"', 'id="result-extracted"', 'data-endpoint="/api/scan/qr"'):
            self.assertIn(needle, html, needle)

    def test_about_page_lists_phase3_engines_setup_guides_and_honesty(self):
        html = self.client.get("/about").get_data(as_text=True)
        for needle in ("Tesseract", "EasyOCR", "pyzbar", "QRCodeDetector", "TESSERACT_SETUP.md",
                       "EASYOCR_SETUP.md", "QR_SETUP.md", "TESTING_GUIDE.md", "never opened"):
            self.assertIn(needle, html, needle)


if __name__ == "__main__":
    unittest.main()
