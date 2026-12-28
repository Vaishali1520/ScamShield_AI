"""QR code detection for ScamShield AI (Phase 3): OpenCV QRCodeDetector + pyzbar.

Both decoders are used when available (OpenCV first, then pyzbar) and several QR
codes in one image are supported. A decoded payload is only returned as text -
nothing here opens, visits or fetches the content.
"""
import importlib.util
import logging
import threading

import image_processor

log = logging.getLogger("scamshield.qr")

PYZBAR_HINT = ("pyzbar needs the Microsoft Visual C++ Redistributable on Windows (and libzbar on "
               "Linux/macOS). Run setup.bat / pip install pyzbar and see docs/QR_SETUP.md.")

_pyzbar_lock = threading.Lock()
_pyzbar_cache = {"loaded": False, "module": None, "error": ""}


class QrUnavailable(RuntimeError):
    """Raised when no QR decoder library is installed or working."""


def _load_pyzbar():
    """Import pyzbar lazily, keeping the real error if its native zbar library cannot be loaded."""
    with _pyzbar_lock:
        if _pyzbar_cache["loaded"]:
            return _pyzbar_cache["module"], _pyzbar_cache["error"]
        _pyzbar_cache["loaded"] = True
        try:
            from pyzbar import pyzbar
            from pyzbar.pyzbar import ZBarSymbol  # noqa: F401 - also confirms the zbar DLL loads
            _pyzbar_cache["module"] = pyzbar
            _pyzbar_cache["error"] = ""
        except Exception as exc:  # noqa: BLE001 - DLL load errors can be OSError too
            _pyzbar_cache["module"] = None
            _pyzbar_cache["error"] = f"{type(exc).__name__}: {exc}"
            log.warning("pyzbar is not available: %s", _pyzbar_cache["error"])
        return _pyzbar_cache["module"], _pyzbar_cache["error"]


def _pyzbar_version():
    try:
        from importlib.metadata import version
        return version("pyzbar")
    except Exception:  # noqa: BLE001
        return None


def qr_status() -> dict:
    """Status of both QR decoders, for the page banner and the status API."""
    opencv_info = image_processor.opencv_status()
    cv_ok = image_processor.opencv_available() and hasattr(image_processor.cv2, "QRCodeDetector")
    opencv_qr = {
        "available": bool(cv_ok),
        "version": opencv_info.get("version"),
        "message": ("OpenCV QRCodeDetector is available." if cv_ok else
                    "OpenCV QRCodeDetector is not available. Install opencv-python-headless "
                    "(see docs/QR_SETUP.md)."),
    }
    module, error = _load_pyzbar()
    installed = importlib.util.find_spec("pyzbar") is not None
    if module is not None:
        version = _pyzbar_version()
        pyzbar_info = {"available": True, "installed": True, "version": version,
                       "message": f"pyzbar {version} is available." if version else "pyzbar is available."}
    else:
        if not installed:
            message = "pyzbar is not installed. Run setup.bat (pip install pyzbar)."
        else:
            message = (f"pyzbar is installed but could not be loaded ({error}). On Windows install the "
                       "Microsoft Visual C++ Redistributable; see docs/QR_SETUP.md.")
        pyzbar_info = {"available": False, "installed": installed, "version": None,
                       "message": message, "setup_hint": PYZBAR_HINT}
    backends = [name for name, info in (("opencv", opencv_qr), ("pyzbar", pyzbar_info)) if info["available"]]
    message = ("QR decoding is available with: " + " and ".join(backends) + "." if backends else
               "No QR decoder is available. Install opencv-python-headless and/or pyzbar - "
               "see docs/QR_SETUP.md.")
    return {"opencv": opencv_qr, "pyzbar": pyzbar_info, "available": bool(backends),
            "backends": backends, "message": message}


def _cv2_decode(image_pil) -> list:
    """Decode QR codes from one PIL image with OpenCV. Returns a list of strings."""
    cv2 = image_processor.cv2
    np = image_processor.np
    arr = cv2.cvtColor(np.array(image_pil.convert("RGB")), cv2.COLOR_RGB2BGR)
    detector = cv2.QRCodeDetector()
    found = []
    if hasattr(detector, "detectAndDecodeMulti"):
        try:
            ok, decoded, _points, _straight = detector.detectAndDecodeMulti(arr)
            if ok and decoded:
                found.extend([text for text in decoded if text])
        except Exception as exc:  # noqa: BLE001 - OpenCV raises cv2.error on odd images
            log.info("OpenCV detectAndDecodeMulti failed: %s", exc)
    if not found:
        try:
            data, _points, _straight = detector.detectAndDecode(arr)
            if data:
                found.append(data)
        except Exception as exc:  # noqa: BLE001
            log.info("OpenCV detectAndDecode failed: %s", exc)
    return found


def _pyzbar_decode(image_pil) -> list:
    """Decode QR codes from one PIL image with pyzbar. Returns a list of strings."""
    module, _error = _load_pyzbar()
    if module is None:
        return []
    from pyzbar.pyzbar import ZBarSymbol
    for candidate in (image_pil, image_pil.convert("L")):
        try:
            results = module.decode(candidate, symbols=[ZBarSymbol.QRCODE])
        except Exception as exc:  # noqa: BLE001
            log.info("pyzbar decode failed: %s", exc)
            continue
        texts = []
        for result in results:
            try:
                texts.append(result.data.decode("utf-8", errors="replace"))
            except Exception:  # noqa: BLE001
                continue
        if texts:
            return texts
    return []


def detect_qr(image, max_codes: int = 5) -> dict:
    """Detect and decode QR codes in a PIL image.

    Returns {"found", "count", "items": [{"content", "found_by"}], "backends_available",
    "backends_used", "notes", "variants_tried"}. Raises QrUnavailable when no decoder
    library is usable. Any link inside a QR code is only returned as text - it is
    NEVER opened.
    """
    status = qr_status()
    if not status["available"]:
        raise QrUnavailable(status["message"])
    variants = image_processor.prepare_qr_variants(image)
    seen, order, used, tried, notes = {}, [], set(), [], []
    for backend in status["backends"]:  # OpenCV first, then pyzbar
        for name, variant in variants:
            tried.append(f"{backend}:{name}")
            contents = _cv2_decode(variant) if backend == "opencv" else _pyzbar_decode(variant)
            for content in contents:
                content = (content or "").replace("\x00", "").strip()
                if not content:
                    continue
                if content not in seen:
                    seen[content] = {"content": content, "found_by": []}
                    order.append(content)
                if backend not in seen[content]["found_by"]:
                    seen[content]["found_by"].append(backend)
                used.add(backend)
    items = [seen[content] for content in order]
    if len(items) > max_codes:
        notes.append(f"{len(items)} QR codes were found; only the first {max_codes} are analysed.")
        items = items[:max_codes]
    if not items:
        notes.append("No readable QR code was found in this image. Make sure the QR code is complete, "
                     "sharp and has a quiet white border around it.")
    return {"found": bool(items), "count": len(items), "items": items,
            "backends_available": status["backends"],
            "backends_used": [b for b in status["backends"] if b in used],
            "notes": notes, "variants_tried": tried}
