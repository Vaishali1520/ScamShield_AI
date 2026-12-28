"""Check the Phase 3 engines on your PC: Tesseract OCR, EasyOCR, OpenCV and pyzbar.

Run from the project folder (virtual environment active):   python check_engines.py

It prints the REAL status of every engine and runs real OCR / QR decoding on the safe
sample images in tests/assets. Missing engines, language data or models are reported
honestly - nothing is faked. Links found in QR codes are only printed, never opened.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import image_processor
import ocr_engine
import qr_detector

ASSETS = BASE / "tests" / "assets"
SHOTS = [
    ("English screenshot", "screenshot_en.png", "en"),
    ("Hindi screenshot", "screenshot_hi.png", "hi"),
    ("Mixed Hindi-English screenshot", "screenshot_mixed.png", "mixed"),
]
QRS = [
    ("QR code with a link", "qr_url.png", "url"),
    ("QR code with normal text", "qr_text.png", "text"),
    ("Two QR codes in one image", "qr_multi.png", "multi"),
    ("Image without any QR code", "no_qr.png", "none"),
]
QR_URL = "https://login-verify.example.com/account"
QR_TEXT = "Your OTP is 123456. Do not share it with anyone."

failures = []
warnings = []


def has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in (text or ""))


def print_status() -> None:
    print("=" * 72)
    print("OCR and QR ENGINE STATUS")
    print("=" * 72)
    ocr = ocr_engine.ocr_status(refresh=True)
    qr = qr_detector.qr_status()
    print("OCR summary :", ocr["message"])
    for name in ("tesseract", "easyocr"):
        info = ocr[name]
        if name == "tesseract":
            print(f"  Tesseract : available={info['available']}  path={info['path']}")
            print(f"              languages={', '.join(info['languages']) or 'none'}")
            print(f"              {info['message']}")
            if info["available"]:
                requested = ocr["languages_requested"]
                missing = [c for c in requested if c not in info["languages"]]
                if missing:
                    warnings.append("Tesseract is missing language data for: " + ", ".join(missing) +
                                    " (Hindi needs hin.traineddata - see docs/TESSERACT_SETUP.md).")
        else:
            print(f"  EasyOCR   : installed={info['installed']}  ready={info['ready']}  state={info['state']}")
            print(f"              {info['message']}")
    cv = ocr["opencv"]
    print(f"  OpenCV    : available={cv['available']}  {cv['message']}")
    print("QR summary  :", qr["message"])
    print(f"  OpenCV QRCodeDetector : available={qr['opencv']['available']}  {qr['opencv']['message']}")
    print(f"  pyzbar                : available={qr['pyzbar']['available']}  {qr['pyzbar']['message']}")
    if not qr["available"]:
        failures.append("No QR decoder is available (install opencv-python-headless and/or pyzbar).")


def check_qr() -> None:
    print("\n" + "=" * 72)
    print("QR CODE DETECTION (real decoding on sample images)")
    print("=" * 72)
    if not qr_detector.qr_status()["available"]:
        print("Skipped: no QR decoder is available (see the status above).")
        return
    for title, filename, expected in QRS:
        path = ASSETS / filename
        print(f"\n- {title} ({filename})")
        if not path.is_file():
            print("  sample image not found - run: python tests/make_sample_images.py")
            warnings.append(f"Missing sample image {filename}")
            continue
        try:
            image = image_processor.load_image(path.read_bytes())
            result = qr_detector.detect_qr(image)
        except Exception as exc:  # noqa: BLE001
            print(f"  ERROR: {type(exc).__name__}: {exc}")
            failures.append(f"QR detection crashed on {filename}: {exc}")
            continue
        contents = [item["content"] for item in result["items"]]
        print(f"  found={result['count']}  decoders used={', '.join(result['backends_used']) or 'none'}")
        for item in result["items"]:
            print(f"  [{', '.join(item['found_by'])}] {item['content']!r}")
        for note in result["notes"]:
            print("  note:", note)
        if expected == "url" and contents != [QR_URL]:
            failures.append(f"{filename}: expected the sample link to be decoded.")
        elif expected == "text" and contents != [QR_TEXT]:
            failures.append(f"{filename}: expected the sample text to be decoded.")
        elif expected == "multi" and not (QR_URL in contents and QR_TEXT in contents):
            failures.append(f"{filename}: expected both QR codes to be decoded.")
        elif expected == "none" and result["count"] != 0:
            failures.append(f"{filename}: a QR code was reported in an image that has none.")
        if not result["found"] and expected != "none":
            print("  -> not decoded (honest result, see note above).")


def check_ocr_engine(engine: str) -> None:
    print("\n" + "=" * 72)
    print(f"OCR WITH {engine.upper()} (real extraction on sample screenshots)")
    print("=" * 72)
    if not ASSETS.is_dir():
        print("tests/assets folder not found - run: python tests/make_sample_images.py")
        failures.append("Sample images are missing (tests/assets).")
        return
    if engine == "easyocr" and not ocr_engine.easyocr_info()["installed"]:
        print("Skipped: EasyOCR is not installed (pip install easyocr).")
        return
    if engine == "tesseract" and not ocr_engine.tesseract_info()["available"]:
        print("Skipped: Tesseract OCR is not installed (see docs/TESSERACT_SETUP.md).")
        return
    for title, filename, kind in SHOTS:
        path = ASSETS / filename
        print(f"\n- {title} ({filename})")
        if not path.is_file():
            if kind == "hi" or kind == "mixed":
                print("  sample image not found - run tests\\make_sample_images.ps1 on Windows.")
            else:
                print("  sample image not found - run: python tests/make_sample_images.py")
            warnings.append(f"Missing sample image {filename}")
            continue
        try:
            image = image_processor.load_image(path.read_bytes())
            result = ocr_engine.extract_text(image, engine=engine)
        except Exception as exc:  # noqa: BLE001
            print(f"  NOT AVAILABLE: {exc}")
            if kind == "en":
                failures.append(f"{engine} could not extract English text: {exc}")
            else:
                warnings.append(f"{engine} could not run on {filename}: {exc}")
            continue
        text = result["text"]
        print(f"  engine used={result['engine_used']}  languages={','.join(result['languages_used'])}"
              f"  missing={','.join(result['languages_missing']) or 'none'}"
              f"  confidence={result['ocr_confidence']}  prepared={result['variant_used']}")
        for note in result["notes"]:
            print("  note:", note)
        print("  extracted text:")
        for line in (text or "(no text found)").splitlines():
            print("    |", line)
        lang_missing = [c for c in result["languages_missing"]]
        if kind == "en":
            if "URGENT" not in text.upper() or "KYC" not in text.upper():
                failures.append(f"{engine}: the English sample was not read correctly.")
        elif kind == "hi":
            if lang_missing:
                warnings.append(f"{engine}: Hindi language data/model missing ({', '.join(lang_missing)}); "
                                "Hindi text cannot be extracted until it is installed.")
            elif not has_devanagari(text):
                failures.append(f"{engine}: the Hindi sample was not read (no Devanagari text found).")
        elif kind == "mixed":
            has_latin = "KYC" in text.upper() or "URGENT" in text.upper()
            if lang_missing and has_latin:
                warnings.append(f"{engine}: mixed screenshot read only partly because Hindi data is missing "
                                f"({', '.join(lang_missing)}).")
            elif not (has_latin and has_devanagari(text)):
                failures.append(f"{engine}: the mixed Hindi-English sample was not read correctly.")
            elif "example.com" not in text.lower():
                warnings.append(f"{engine}: the link in the mixed sample was not read exactly "
                                "(OCR can misread URL characters - always review the extracted text).")


def main() -> int:
    print_status()
    check_qr()
    ocr = ocr_engine.ocr_status()
    if ocr["tesseract"]["available"]:
        check_ocr_engine("tesseract")
    else:
        print("\nTesseract OCR is not installed - skipping Tesseract tests (see docs/TESSERACT_SETUP.md).")
    if ocr["easyocr"]["installed"]:
        print("\nNote: EasyOCR downloads its models on its first run (internet needed once).")
        check_ocr_engine("easyocr")
    else:
        print("\nEasyOCR is not installed - skipping EasyOCR tests (see docs/EASYOCR_SETUP.md).")
    if not ocr["available"]:
        failures.append("No OCR engine is available (install Tesseract OCR and/or EasyOCR).")

    print("\n" + "=" * 72)
    if warnings:
        print("WARNINGS:")
        for message in dict.fromkeys(warnings):
            print("  -", message)
    print("RESULT:", "some checks FAILED (see above)" if failures else "OCR and QR engines ran OK")
    for message in dict.fromkeys(failures):
        print("  -", message)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
