"""OCR engines for ScamShield AI (Phase 3): Tesseract OCR and EasyOCR.

Honesty rules:
  * An engine is only reported as available when it is really installed AND the
    needed language data is present. Nothing here invents or guesses text.
  * If no engine can run, OcrUnavailable is raised with a clear message. The
    web app then tells the user what is missing instead of pretending OCR worked.
  * EasyOCR is reported as "ready" only after its reader really initialised.

Language support:
  * Tesseract uses the codes "eng" (English) and "hin" (Hindi), passed together
    as "eng+hin" so mixed Hindi-English screenshots are read in one pass.
  * EasyOCR uses "en" (English) and "hi" (Hindi).
"""
import logging
import os
import re
import shutil
import threading
from importlib.util import find_spec
from pathlib import Path

import image_processor
from config import Config

log = logging.getLogger("scamshield.ocr")

ENGINES = ("auto", "tesseract", "easyocr")
TESSERACT_LANG_LABELS = {"eng": "English", "hin": "Hindi"}
EASYOCR_LANG_LABELS = {"en": "English", "hi": "Hindi"}

TESSERACT_SETUP_HINT = (
    "Install Tesseract OCR for Windows (the UB Mannheim / stweil installer), keep 'English' and also tick "
    "'Hindi' in the installer, then restart ScamShield AI. Full steps: docs/TESSERACT_SETUP.md."
)
EASYOCR_SETUP_HINT = (
    "Install EasyOCR with setup.bat (pip install easyocr). The first OCR run with EasyOCR downloads its "
    "models (internet needed once) into the model_cache/easyocr folder. Full steps: docs/EASYOCR_SETUP.md."
)


class OcrUnavailable(RuntimeError):
    """Raised when OCR cannot run at all (missing package, binary, language data or model)."""

    def __init__(self, message: str, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


class EngineUnavailable(RuntimeError):
    """Raised by ONE engine when it cannot run; in 'auto' mode other engines may still work."""


# ---------------------------------------------------------------------------
# Tesseract OCR
# ---------------------------------------------------------------------------
_tess_lock = threading.Lock()
_tess_cache = {"info": None}


def _tesseract_candidates():
    env_cmd = (os.environ.get("SCAMSHIELD_TESSERACT_CMD") or os.environ.get("TESSERACT_CMD")
               or getattr(Config, "TESSERACT_CMD", ""))
    if env_cmd:
        yield Path(env_cmd).expanduser()
    found = shutil.which("tesseract")
    if found:
        yield Path(found)
    if os.name == "nt":
        bases = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for base in bases:
            if base:
                yield Path(base) / "Tesseract-OCR" / "tesseract.exe"
                yield Path(base) / "Programs" / "Tesseract-OCR" / "tesseract.exe"
    else:
        for path in ("/usr/bin/tesseract", "/usr/local/bin/tesseract", "/opt/homebrew/bin/tesseract",
                     "/snap/bin/tesseract"):
            yield Path(path)


def _find_tessdata(exe_path):
    """Locate the folder that holds the *.traineddata language files."""
    candidates = []
    env_dir = os.environ.get("TESSDATA_PREFIX") or getattr(Config, "TESSDATA_PREFIX", "")
    if env_dir:
        candidates.append(Path(env_dir))
        candidates.append(Path(env_dir) / "tessdata")
    if exe_path is not None:
        candidates += [
            exe_path.parent / "tessdata",
            exe_path.parent.parent / "share" / "tessdata",
            exe_path.parent.parent / "share" / "tesseract-ocr" / "tessdata",
        ]
    candidates += [
        Path("/usr/share/tesseract-ocr/5/tessdata"),
        Path("/usr/share/tesseract-ocr/4.00/tessdata"),
        Path("/usr/share/tessdata"),
        Path("/opt/homebrew/share/tessdata"),
    ]
    for candidate in candidates:
        try:
            if candidate.is_dir() and any(candidate.glob("*.traineddata")):
                return candidate
        except OSError:
            continue
    return None


def _detect_tesseract() -> dict:
    info = {"engine": "tesseract", "available": False, "path": None, "version": None,
            "languages": [], "tessdata_dir": None, "message": "", "setup_hint": TESSERACT_SETUP_HINT}
    if find_spec("pytesseract") is None:
        info["message"] = ("The 'pytesseract' package is not installed. Run setup.bat (or pip install "
                           "pytesseract) to install it.")
        return info
    exe = None
    for candidate in _tesseract_candidates():
        try:
            if candidate.is_file():
                exe = candidate.resolve()
                break
        except OSError:
            continue
    if exe is None:
        info["message"] = ("Tesseract OCR is not installed or was not found in the usual folders. Install it "
                           "(see docs/TESSERACT_SETUP.md) or set SCAMSHIELD_TESSERACT_CMD to tesseract.exe.")
        return info
    try:
        import pytesseract
    except Exception as exc:  # noqa: BLE001
        info["message"] = f"pytesseract could not be imported ({type(exc).__name__}: {exc})."
        return info
    pytesseract.pytesseract.tesseract_cmd = str(exe)
    tessdata = _find_tessdata(exe)
    if tessdata is not None and not os.environ.get("TESSDATA_PREFIX"):
        os.environ["TESSDATA_PREFIX"] = str(tessdata)
    try:
        version = str(pytesseract.get_tesseract_version())
    except Exception as exc:  # noqa: BLE001
        info.update({"path": str(exe),
                     "message": (f"Tesseract was found at {exe} but could not be started "
                                 f"({type(exc).__name__}). The installation may be incomplete.")})
        return info
    languages = []
    try:
        languages = sorted(pytesseract.get_languages(config=""))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not list Tesseract languages: %s", exc)
    if not languages and tessdata is not None:
        languages = sorted(p.stem for p in tessdata.glob("*.traineddata"))
    info.update({"available": True, "path": str(exe), "version": version, "languages": languages,
                 "tessdata_dir": str(tessdata) if tessdata else None})
    if languages:
        info["message"] = (f"Tesseract {version} found at {exe}. Installed language data: "
                           f"{', '.join(languages)}.")
    else:
        info["message"] = (f"Tesseract {version} found at {exe}, but no language data (*.traineddata) was found. "
                           "Install eng.traineddata and hin.traineddata (see docs/TESSERACT_SETUP.md).")
    return info


def tesseract_info(refresh: bool = False) -> dict:
    with _tess_lock:
        if _tess_cache["info"] is None or refresh:
            _tess_cache["info"] = _detect_tesseract()
        return dict(_tess_cache["info"])


def _clean_text(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", line).strip()
             for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    cleaned = []
    for line in lines:
        if line:
            cleaned.append(line)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")
    return "\n".join(cleaned).strip()


def _meaningful_count(text: str) -> int:
    """Count letters/digits and Devanagari characters (matras included)."""
    return sum(1 for ch in text if ch.isalnum() or "\u0900" <= ch <= "\u097F")


def extract_tesseract(image, languages=None) -> dict:
    """Run Tesseract (pytesseract) on the image. Raises EngineUnavailable with a clear reason."""
    languages = list(languages or Config.OCR_TESSERACT_LANGUAGES)
    info = tesseract_info()
    if not info["available"]:
        raise EngineUnavailable(info["message"])
    import pytesseract

    installed = set(info["languages"])
    usable = [code for code in languages if code in installed]
    missing = [code for code in languages if code not in installed]
    if not usable:
        raise EngineUnavailable(
            "Tesseract is installed, but the language data it needs is missing: "
            f"{', '.join(languages)}. Installed language data: {', '.join(sorted(installed)) or 'none'}. "
            "Download eng.traineddata and hin.traineddata into the tessdata folder "
            "(see docs/TESSERACT_SETUP.md)."
        )
    pre = image_processor.preprocess_for_ocr(image)
    lang_arg = "+".join(usable)
    tconfig = "--oem 3 --psm 3"
    notes = []
    if missing:
        labels = [f"{code} ({TESSERACT_LANG_LABELS.get(code, code)})" for code in missing]
        notes.append("Tesseract language data missing for: " + ", ".join(labels) +
                     ". Text in that language may not be extracted. See docs/TESSERACT_SETUP.md.")

    best_text, best_variant, best_score = "", None, -1
    for name, variant in pre["variants"]:
        try:
            text = _clean_text(pytesseract.image_to_string(variant, lang=lang_arg, config=tconfig))
        except pytesseract.TesseractError as exc:
            log.warning("Tesseract failed on variant %s: %s", name, exc)
            continue
        except Exception as exc:  # noqa: BLE001
            raise EngineUnavailable(f"Tesseract could not read the image ({type(exc).__name__}: {exc}).")
        score = _meaningful_count(text)
        if score > best_score:
            best_text, best_variant, best_score = text, (name, variant), score
        if score >= 8:  # good enough - no need to try fallback variants
            break
    if best_variant is None:
        raise EngineUnavailable(
            "Tesseract could not read the image (it returned an error for every prepared version of it).")

    mean_conf = None
    if best_text:
        try:
            data = pytesseract.image_to_data(best_variant[1], lang=lang_arg, config=tconfig,
                                             output_type=pytesseract.Output.DICT)
            confs = []
            for value in data.get("conf", []):
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
                if value >= 0:
                    confs.append(value)
            if confs:
                mean_conf = round(sum(confs) / len(confs) / 100.0, 4)
        except Exception as exc:  # noqa: BLE001
            log.info("Could not compute Tesseract word confidence: %s", exc)
    if not best_text:
        notes.append("Tesseract ran but found no readable text in the image.")
    return {"engine": "tesseract", "text": best_text, "languages_used": usable,
            "languages_missing": missing, "preprocessing": pre["steps"],
            "variant_used": best_variant[0], "ocr_confidence": mean_conf, "notes": notes}


# ---------------------------------------------------------------------------
# EasyOCR
# ---------------------------------------------------------------------------
_easy_lock = threading.Lock()
_easy_init_lock = threading.Lock()
_easy_infer_lock = threading.Lock()
_easy = {"state": "not_started", "message": "", "reader": None, "languages": [], "missing": []}


def easyocr_info() -> dict:
    installed = find_spec("easyocr") is not None
    with _easy_lock:
        state, message, languages = _easy["state"], _easy["message"], list(_easy["languages"])
    info = {"engine": "easyocr", "installed": installed, "ready": installed and state == "ready",
            "state": state if installed else "not_installed", "languages": languages,
            "message": message, "setup_hint": EASYOCR_SETUP_HINT}
    if not installed:
        info["state"] = "not_installed"
        info["message"] = "The 'easyocr' package is not installed. Run setup.bat (pip install easyocr)."
    elif state == "not_started":
        info["message"] = ("EasyOCR is installed. Its models are downloaded on the first OCR run with EasyOCR "
                           "(internet needed once).")
    return info


def _friendly_easyocr_error(exc: Exception) -> str:
    text = str(exc)
    lowered = text.lower()
    network_hints = ("downloading", "url", "connection", "timed out", "timeout", "ssl", "resolve",
                     "network", "http", "max retries", "failed to download", "modulenotfounderror")
    if any(hint in lowered for hint in network_hints):
        return ("EasyOCR could not download or load its models. Connect to the internet for the first run "
                f"and try again. (Details: {type(exc).__name__}: {text[:160]})")
    return f"EasyOCR failed to start ({type(exc).__name__}: {text[:200]}). See docs/EASYOCR_SETUP.md."


def _init_easyocr(languages):
    """Create (once) and cache the EasyOCR reader for the requested languages.
    Returns (reader, loaded_languages, missing_languages)."""
    if find_spec("easyocr") is None:
        raise EngineUnavailable("The 'easyocr' package is not installed. Run setup.bat (pip install easyocr).")
    with _easy_lock:
        if _easy["reader"] is not None:
            loaded = list(_easy["languages"])
            return _easy["reader"], loaded, [c for c in languages if c not in loaded]
    with _easy_init_lock:
        with _easy_lock:
            if _easy["reader"] is not None:
                loaded = list(_easy["languages"])
                return _easy["reader"], loaded, [c for c in languages if c not in loaded]
            _easy.update({"state": "loading",
                          "message": ("EasyOCR is starting. The first run downloads its models, which can "
                                      "take a few minutes...")})
        try:
            import easyocr

            model_dir = Path(Config.EASYOCR_MODEL_DIR)
            model_dir.mkdir(parents=True, exist_ok=True)
            wanted = list(languages)
            loaded, missing = wanted, []
            try:
                reader = easyocr.Reader(wanted, gpu=False, model_storage_directory=str(model_dir),
                                        download_enabled=True, verbose=False)
            except Exception as first_exc:  # noqa: BLE001
                if len(wanted) > 1 and "en" in wanted:
                    # Hindi model may be unavailable; fall back to English only but say so honestly.
                    try:
                        reader = easyocr.Reader(["en"], gpu=False, model_storage_directory=str(model_dir),
                                                download_enabled=True, verbose=False)
                        loaded, missing = ["en"], [c for c in wanted if c != "en"]
                    except Exception:  # noqa: BLE001
                        raise first_exc
                else:
                    raise
            message = "EasyOCR is ready (languages: " + ", ".join(
                EASYOCR_LANG_LABELS.get(c, c) for c in loaded) + ")."
            if missing:
                message = ("EasyOCR is ready for English only: the model for " +
                           ", ".join(EASYOCR_LANG_LABELS.get(c, c) for c in missing) +
                           " could not be loaded. See docs/EASYOCR_SETUP.md.")
            with _easy_lock:
                _easy.update({"state": "ready", "reader": reader, "languages": loaded,
                              "missing": missing, "message": message})
            return reader, list(loaded), list(missing)
        except Exception as exc:  # noqa: BLE001
            log.exception("EasyOCR failed to initialise")
            message = _friendly_easyocr_error(exc)
            with _easy_lock:
                _easy.update({"state": "error", "reader": None, "message": message})
            raise EngineUnavailable(message)


def _group_easyocr_lines(detections):
    """Turn EasyOCR detections [(bbox, text, conf)] into reading-order lines + mean confidence."""
    items = []
    for detection in detections:
        try:
            bbox, text, conf = detection[0], detection[1], detection[2]
        except (TypeError, IndexError):
            continue
        text = (text or "").strip()
        if not text:
            continue
        try:
            ys = [float(point[1]) for point in bbox]
            xs = [float(point[0]) for point in bbox]
            top, bottom, left = min(ys), max(ys), min(xs)
        except Exception:  # noqa: BLE001
            top = bottom = left = 0.0
        height = max(1.0, bottom - top)
        items.append({"text": text, "conf": float(conf), "left": left,
                      "center": (top + bottom) / 2.0, "height": height})
    if not items:
        return "", None
    heights = sorted(i["height"] for i in items)
    median_h = heights[len(heights) // 2]
    items.sort(key=lambda i: (i["center"], i["left"]))
    lines = []
    for item in items:
        for line in lines:
            if abs(item["center"] - line["center"]) <= max(median_h * 0.6, line["height"] * 0.5):
                line["items"].append(item)
                line["center"] = sum(i["center"] for i in line["items"]) / len(line["items"])
                break
        else:
            lines.append({"center": item["center"], "height": item["height"], "items": [item]})
    lines.sort(key=lambda line: line["center"])
    out_lines = []
    for line in lines:
        line["items"].sort(key=lambda i: i["left"])
        out_lines.append(" ".join(i["text"] for i in line["items"]))
    mean_conf = round(sum(i["conf"] for i in items) / len(items), 4)
    return "\n".join(out_lines).strip(), mean_conf


def extract_easyocr(image, languages=None) -> dict:
    """Run EasyOCR on the image. Raises EngineUnavailable with a clear reason."""
    languages = list(languages or Config.OCR_EASYOCR_LANGUAGES)
    reader, loaded_langs, missing = _init_easyocr(languages)
    pre = image_processor.preprocess_for_ocr(image)
    notes = []
    if missing:
        labels = [f"{code} ({EASYOCR_LANG_LABELS.get(code, code)})" for code in missing]
        notes.append("EasyOCR could not load the model for: " + ", ".join(labels) +
                     ". Text in that language may not be extracted. See docs/EASYOCR_SETUP.md.")
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        cv2 = np = None
    best_text, best_variant, best_conf = "", None, None
    for name, variant in pre["variants"][:2]:
        with _easy_infer_lock:
            try:
                if cv2 is not None and np is not None:
                    # EasyOCR expects OpenCV-style BGR arrays for numpy input.
                    array = cv2.cvtColor(np.array(variant.convert("RGB")), cv2.COLOR_RGB2BGR)
                    detections = reader.readtext(array, detail=1, paragraph=False, batch_size=1)
                else:
                    detections = reader.readtext(variant, detail=1, paragraph=False, batch_size=1)
            except Exception as exc:  # noqa: BLE001
                raise EngineUnavailable(
                    f"EasyOCR could not read the image ({type(exc).__name__}: {str(exc)[:160]}).")
        text, conf = _group_easyocr_lines(detections)
        if _meaningful_count(text) > _meaningful_count(best_text):
            best_text, best_variant, best_conf = text, name, conf
        if _meaningful_count(best_text) >= 8:
            break
    if not best_text:
        notes.append("EasyOCR ran but found no readable text in the image.")
    return {"engine": "easyocr", "text": best_text, "languages_used": loaded_langs,
            "languages_missing": missing, "preprocessing": pre["steps"],
            "variant_used": best_variant or pre["variants"][0][0], "ocr_confidence": best_conf,
            "notes": notes}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def ocr_status(refresh: bool = False) -> dict:
    """Status of both OCR engines, for the page banner and the status API."""
    t = tesseract_info(refresh=refresh)
    e = easyocr_info()
    if t["available"]:
        summary = f"Tesseract OCR is available (version {t['version']})."
        absent = [c for c in Config.OCR_TESSERACT_LANGUAGES if c not in t["languages"]]
        if absent:
            summary += (" Warning: missing Tesseract language data for " +
                        ", ".join(TESSERACT_LANG_LABELS.get(c, c) for c in absent) + ".")
    elif e["installed"]:
        summary = "Tesseract OCR is not available; EasyOCR is installed and will be used (models download once)."
    else:
        summary = ("No OCR engine is available yet. Install Tesseract OCR (docs/TESSERACT_SETUP.md) or EasyOCR "
                   "(docs/EASYOCR_SETUP.md).")
    return {"tesseract": t, "easyocr": e, "opencv": image_processor.opencv_status(),
            "available": bool(t["available"] or e["installed"]),
            "languages_requested": list(Config.OCR_TESSERACT_LANGUAGES), "message": summary}


def _finalise(result: dict, requested: str, attempts: list) -> dict:
    result = dict(result)
    notes = list(result.get("notes") or [])
    for attempt in attempts:
        if not attempt["ok"] and attempt["engine"] != result.get("engine"):
            notes.append(f"{attempt['engine'].capitalize()} could not be used: {attempt['message']}")
    result.update({"engine_requested": requested, "engine_used": result["engine"],
                   "available": True, "attempts": attempts, "notes": notes})
    return result


def extract_text(image, engine=None) -> dict:
    """Extract text from an image with Tesseract and/or EasyOCR.

    engine: "auto" (Tesseract first, then EasyOCR), "tesseract" or "easyocr".
    Returns the extracted text with full provenance (engine used, languages,
    preprocessing steps, notes). Raises OcrUnavailable when NO engine could run.
    """
    engine = (engine or Config.OCR_ENGINE or "auto").strip().lower()
    if engine not in ENGINES:
        raise OcrUnavailable(f"Unknown OCR engine '{engine}'. Choose auto, tesseract or easyocr.")
    order = ["tesseract", "easyocr"] if engine == "auto" else [engine]
    attempts = []
    best_empty = None
    for name in order:
        try:
            if name == "tesseract":
                result = extract_tesseract(image)
            else:
                result = extract_easyocr(image)
        except EngineUnavailable as exc:
            attempts.append({"engine": name, "ok": False, "message": str(exc)})
            continue
        attempts.append({"engine": name, "ok": True,
                         "message": f"{name.capitalize()} extracted the text."})
        if _meaningful_count(result["text"]) > 0:
            return _finalise(result, engine, attempts)
        if best_empty is None:  # keep the preferred engine's result; in auto mode try the other one
            best_empty = result
    if best_empty is not None:
        return _finalise(best_empty, engine, attempts)
    message = "OCR is not available on this computer. " + " ".join(
        f"{attempt['engine'].capitalize()}: {attempt['message']}" for attempt in attempts)
    raise OcrUnavailable(message, attempts=attempts)
