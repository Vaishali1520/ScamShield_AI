"""ScamShield AI - Flask application (Phase 1 foundation + Phase 2 AI models + Phase 3 OCR/QR + Phase 4 dashboard/history)."""
import json
import logging
import re
import secrets
import threading
import time

from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

import content_analyzer
import database as db
import image_processor
import message_detector
import model_loader
import ocr_engine
import qr_detector
import url_detector
from config import Config
from services.guidance import guidance as safety_guidance
from services.validators import ValidationError, validate_image, validate_message, validate_url

PAGES = [
    ("dashboard", "Dashboard", "grid"),
    ("message_scanner", "Message Scanner", "message"),
    ("url_scanner", "URL Scanner", "link"),
    ("screenshot_scanner", "Screenshot Scanner", "image"),
    ("qr_scanner", "QR Scanner", "qr"),
    ("history", "Scan History", "clock"),
    ("about", "About Project", "info"),
]

TYPE_LABELS = {"message": "Message", "url": "URL", "screenshot": "Screenshot", "qr": "QR Code"}
VERDICT_LABELS = {
    "safe": "Likely Safe",
    "suspicious": "Suspicious",
    "scam": "Potential Scam",
    "not_analyzed": "Not analysed",
}
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,100}$")


def _parse_details(raw) -> dict:
    """Parse the stored details JSON defensively; old or damaged rows simply give {}."""
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _clean_ocr_meta(value):
    """Whitelist the optional OCR metadata sent back by the Screenshot Scanner review step."""
    if not isinstance(value, dict):
        return None

    def _text(v, limit=40):
        return v.strip()[:limit] if isinstance(v, str) and v.strip() else ""

    def _langs(v):
        if not isinstance(v, list):
            return []
        return [s.strip()[:20] for s in v if isinstance(s, str) and s.strip()][:10]

    meta = {
        "engine_used": _text(value.get("engine_used")),
        "languages_used": _langs(value.get("languages_used")),
        "languages_missing": _langs(value.get("languages_missing")),
    }
    return meta if (meta["engine_used"] or meta["languages_used"]) else None


def _ocr_summary(extracted: dict) -> dict:
    """OCR details that are safe to show to the user (never any image content)."""
    keys = ("engine_requested", "engine_used", "languages_used", "languages_missing", "preprocessing",
            "variant_used", "ocr_confidence", "notes", "attempts")
    return {k: extracted.get(k) for k in keys}


def _qr_history_label(result: dict) -> str:
    """Privacy-safe history label for a QR scan: links keep the domain only, text keeps only its length."""
    items = result.get("analyses") or []
    urls = list(dict.fromkeys(i.get("domain") for i in items
                              if i.get("content_type") == "url" and i.get("domain")))
    texts = [i for i in items if i.get("content_type") == "text"]
    if urls and not texts:
        return ("QR link: " + ", ".join(urls))[:200]
    if texts and not urls:
        return f"QR text ({sum(len(i.get('content') or '') for i in texts)} characters)"
    if texts and urls:
        return ("QR content: link(s) to " + ", ".join(urls) +
                f" + text ({sum(len(i.get('content') or '') for i in texts)} characters)")[:250]
    return "QR image (content not analysed)"


def create_app(test_config=None, preload_models=False) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    model_loader.configure(
        app.config["MODEL_CACHE_DIR"],
        [message_detector.make_spec(app.config["MESSAGE_MODEL_ID"]), url_detector.make_spec(app.config["URL_MODEL_ID"])],
    )
    if preload_models:  # start downloading/loading in the background so pages stay responsive
        for key in (message_detector.MODEL_KEY, url_detector.MODEL_KEY):
            model_loader.ensure_loading(key)

    app.teardown_appcontext(db.close_db)
    db.init_db(app)  # creates tables automatically if missing

    # ---------- security helpers ----------
    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    def check_csrf() -> None:
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, description="Security token missing or expired. Please refresh the page and try again.")

    @app.context_processor
    def inject_globals():
        return {
            "nav_pages": PAGES,
            "csrf_token": csrf_token,
            "type_labels": TYPE_LABELS,
            "verdict_labels": VERDICT_LABELS,
            "current_endpoint": "history" if request.endpoint == "scan_detail" else request.endpoint,
        }

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'"
        )
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"   # live statistics must never be cached
        return resp

    def read_image_upload(file_storage):
        """Validate an uploaded image with the app's size, format and pixel limits."""
        return validate_image(
            file_storage, app.config["MAX_IMAGE_BYTES"], app.config["ALLOWED_IMAGE_FORMATS"],
            max_pixels=app.config.get("MAX_IMAGE_PIXELS", 25_000_000),
        )

    def clean_ocr_engine(value) -> str:
        engine = (value or app.config["OCR_ENGINE"] or "auto").strip().lower()
        if engine not in ocr_engine.ENGINES:
            raise ValidationError("Unknown OCR engine. Please choose auto, tesseract or easyocr.")
        return engine

    # ---------- page routes ----------
    @app.get("/")
    def dashboard():
        stats = db.get_stats()
        recent = db.get_recent(app.config["RECENT_ACTIVITY_COUNT"])
        return render_template("dashboard.html", stats=stats, recent=recent, stats_json=json.dumps(stats))

    @app.get("/message")
    def message_scanner():
        return render_template("message_scanner.html", max_chars=app.config["MAX_MESSAGE_CHARS"])

    @app.get("/url")
    def url_scanner():
        return render_template("url_scanner.html", max_chars=app.config["MAX_URL_CHARS"])

    @app.get("/screenshot")
    def screenshot_scanner():
        return render_template("screenshot_scanner.html", max_chars=app.config["MAX_MESSAGE_CHARS"],
                               default_ocr_engine=app.config["OCR_ENGINE"])

    @app.get("/qr")
    def qr_scanner():
        return render_template("qr_scanner.html")

    @app.get("/history")
    def history():
        page = request.args.get("page", 1, type=int)
        scan_type = request.args.get("type", "")
        verdict = request.args.get("verdict", "")
        # Unknown filter values are ignored instead of being echoed back into the page.
        scan_type = scan_type if scan_type in db.SCAN_TYPES else ""
        verdict = verdict if verdict in db.VERDICTS else ""
        search = (request.args.get("q") or "").strip()[:100]
        rows, total, page, pages = db.get_history(
            page, app.config["HISTORY_PAGE_SIZE"], scan_type or None, verdict or None, search or None
        )
        return render_template(
            "history.html", rows=rows, total=total, page=page, pages=pages,
            f_type=scan_type, f_verdict=verdict, f_search=search,
        )

    @app.get("/history/<int:scan_id>")
    def scan_detail(scan_id):
        """Details of one stored scan (only the minimal, non-personal details that were saved)."""
        row = db.get_scan(scan_id)
        if row is None:
            abort(404)
        details = _parse_details(row["details_json"])
        analyses = details.get("analyses") if isinstance(details.get("analyses"), list) else []
        analyses = [a for a in analyses if isinstance(a, dict)]
        base = safety_guidance(row["verdict"], row["scan_type"])
        stored_steps = details.get("recommended_steps")
        steps = [s for s in stored_steps if isinstance(s, str)] if isinstance(stored_steps, list) else []
        guide = {
            "action": details.get("recommended_action") if isinstance(details.get("recommended_action"), str)
            else base["recommended_action"],
            "steps": steps or base["recommended_steps"],
            "note": (details.get("guidance_note") if isinstance(details.get("guidance_note"), str)
                     else base["guidance_note"]),
        }
        indicators = details.get("indicators") if isinstance(details.get("indicators"), list) else []
        indicators = [i for i in indicators if isinstance(i, str)]
        probabilities = details.get("probabilities") if isinstance(details.get("probabilities"), dict) else {}
        probabilities = {k: v for k, v in probabilities.items() if isinstance(v, (int, float))}
        ocr = details.get("ocr") if isinstance(details.get("ocr"), dict) else None
        qr = details.get("qr") if isinstance(details.get("qr"), dict) else None
        raw_notes = details.get("notes") if isinstance(details.get("notes"), list) else []
        notes = [n for n in raw_notes if isinstance(n, str)]
        return render_template(
            "scan_detail.html", scan=row, details=details, analyses=analyses, guide=guide,
            indicators=indicators, indicators_note=details.get("indicators_note") or "",
            probabilities=probabilities, ocr=ocr, qr=qr, notes=notes,
        )

    @app.post("/history/<int:scan_id>/delete")
    def history_delete(scan_id):
        check_csrf()
        back = request.form.get("next", "")
        # Only allow going back to the history list (never to another site or another path).
        safe_back = (
            isinstance(back, str)
            and (back == "/history" or back.startswith("/history?"))
            and "\\" not in back and "\r" not in back and "\n" not in back
        )
        if not safe_back:
            back = url_for("history")
        if db.delete_scan(scan_id):
            flash(f"Scan #{scan_id} was deleted from history.", "success")
        else:
            flash(f"Scan #{scan_id} was not found. It may already have been deleted.", "error")
        return redirect(back)

    @app.post("/history/clear")
    def history_clear():
        check_csrf()
        db.clear_history()
        flash("Scan history cleared.", "success")
        return redirect(url_for("history"))

    @app.get("/about")
    def about():
        return render_template("about.html")

    # ---------- JSON API used by the scanner pages ----------
    # Duplicate protection: a repeated front-end request with the same request_id reuses the
    # first saved result instead of inserting a second row (double click, network retry, ...).
    idempotency_lock = threading.Lock()
    idempotency_cache = {}          # "scan_type:request_id" -> (stored_at, response_payload)
    idempotency_ttl = 600           # seconds
    idempotency_max = 200

    def clean_request_id(value):
        if isinstance(value, str) and REQUEST_ID_RE.match(value.strip()):
            return value.strip()
        return None

    def finish_scan(scan_type, input_text, result, stored=None, request_id=None):
        """Save the scan. Only minimal, non-personal details are stored in the database."""
        key = f"{scan_type}:{request_id}" if request_id else None
        if key:
            now = time.monotonic()
            with idempotency_lock:
                for old in [k for k, v in idempotency_cache.items() if now - v[0] > idempotency_ttl]:
                    idempotency_cache.pop(old, None)
                cached = idempotency_cache.get(key)
            if cached is not None:
                return jsonify(cached[1])
        scan_id = db.save_scan(
            scan_type, input_text, result["verdict"], result["label"],
            stored if stored is not None else result, result.get("is_demo", True),
            confidence=result.get("confidence"), model_prediction=result.get("model_prediction"),
            model_id=result.get("model_id"),
        )
        payload = {"ok": True, "scan_id": scan_id, "result": result,
                   "verdict_label": VERDICT_LABELS[result["verdict"]]}
        if key:
            with idempotency_lock:
                idempotency_cache[key] = (time.monotonic(), payload)
                if len(idempotency_cache) > idempotency_max:
                    oldest = sorted(idempotency_cache, key=lambda k: idempotency_cache[k][0])
                    for old in oldest[:len(idempotency_cache) - idempotency_max]:
                        idempotency_cache.pop(old, None)
        return jsonify(payload)

    def model_unavailable_response(err):
        return jsonify(ok=False, error=str(err), model_state=err.state), 503

    def minimal_details(result, **extra):
        keep = ("verdict", "label", "model_prediction", "model_id", "confidence", "probabilities",
                "explanation", "indicators", "indicators_note", "recommended_action", "recommended_steps",
                "guidance_note", "url_opened")
        data = {k: result[k] for k in keep if k in result}
        data.update(extra)
        return data

    @app.post("/api/scan/message")
    def api_scan_message():
        check_csrf()
        payload = request.get_json(silent=True)
        payload = payload if isinstance(payload, dict) else {}
        text = validate_message(payload.get("text"), app.config["MAX_MESSAGE_CHARS"])
        try:
            result = message_detector.analyze_message(text)
        except model_loader.ModelUnavailable as err:
            return model_unavailable_response(err)
        except Exception:
            app.logger.exception("Message analysis failed")
            return jsonify(ok=False, error="The message could not be analysed because of an internal model error."), 500
        # The message text itself is NOT stored (it may contain personal data).
        label = f"Message ({len(text)} characters, {result['language']})"
        return finish_scan("message", label, result, minimal_details(result, language=result["language"]),
                           request_id=clean_request_id(payload.get("request_id")))

    @app.post("/api/scan/url")
    def api_scan_url():
        check_csrf()
        payload = request.get_json(silent=True)
        payload = payload if isinstance(payload, dict) else {}
        raw = payload.get("url")
        normalised = validate_url(raw, app.config["MAX_URL_CHARS"])
        try:
            result = url_detector.analyze_url(raw.strip(), normalised)
        except model_loader.ModelUnavailable as err:
            return model_unavailable_response(err)
        except Exception:
            app.logger.exception("URL analysis failed")
            return jsonify(ok=False, error="The URL could not be analysed because of an internal model error."), 500
        # Only the domain is stored, not the path or query (they can contain tokens or personal data).
        return finish_scan("url", result["domain"], result, minimal_details(result, domain=result["domain"]),
                           request_id=clean_request_id(payload.get("request_id")))

    @app.get("/api/models/status")
    def api_models_status():
        return jsonify(model_loader.get_all_status())

    @app.get("/api/ocr/status")
    def api_ocr_status():
        """Availability of the Phase 3 OCR and QR engines (never claims an engine works if it does not)."""
        refresh = request.args.get("refresh") == "1"
        return jsonify({"ocr": ocr_engine.ocr_status(refresh=refresh), "qr": qr_detector.qr_status()})

    @app.post("/api/models/<key>/load")
    def api_models_load(key):
        check_csrf()
        if key not in (message_detector.MODEL_KEY, url_detector.MODEL_KEY):
            abort(404)
        return jsonify(model_loader.ensure_loading(key, retry=True))

    @app.post("/api/ocr/extract")
    def api_ocr_extract():
        """Step 1 of the Screenshot Scanner: run OCR only (not saved to history) so the
        user can review/correct the extracted text before it is analysed."""
        check_csrf()
        f = request.files.get("image")
        data, fmt = read_image_upload(f)
        engine = clean_ocr_engine(request.form.get("engine"))
        try:
            image = image_processor.load_image(data)
            extracted = ocr_engine.extract_text(image, engine=engine)
        except ValueError as err:
            raise ValidationError(str(err))
        except ocr_engine.OcrUnavailable as err:
            return jsonify(ok=False, error=str(err), ocr_status=ocr_engine.ocr_status(),
                           attempts=err.attempts), 503
        return jsonify(ok=True, text=extracted["text"], ocr=_ocr_summary(extracted),
                       image={"format": fmt, "width": image.width, "height": image.height})

    @app.post("/api/scan/screenshot")
    def api_scan_screenshot():
        check_csrf()
        payload = request.get_json(silent=True) if request.is_json else None
        request_id = (clean_request_id(payload.get("request_id") if isinstance(payload, dict) else None)
                      or clean_request_id(request.form.get("request_id")))
        try:
            if isinstance(payload, dict) and "text" in payload:
                # Step 2 of the Screenshot Scanner: the text reviewed/edited by the user.
                text = validate_message(payload.get("text"), app.config["MAX_MESSAGE_CHARS"])
                result = content_analyzer.aggregate(
                    content_analyzer.analyze_extracted_text(text), extracted_text=text,
                    notice=content_analyzer.SCREENSHOT_NOTICE, scan_kind="screenshot",
                    ocr=_clean_ocr_meta(payload.get("ocr")))
            else:
                # One-step use of the API (e.g. scripts): upload an image and let the server run OCR first.
                f = request.files.get("image")
                if f is None:
                    raise ValidationError("Please upload a screenshot or send the extracted text.")
                data, fmt = read_image_upload(f)
                image = image_processor.load_image(data)
                engine = clean_ocr_engine(request.form.get("engine"))
                extracted = ocr_engine.extract_text(image, engine=engine)
                text = (extracted.get("text") or "").strip()
                if not text:
                    return jsonify(ok=False, error=("No readable text was found in this screenshot by OCR. "
                                                    "Try a clearer image or review the text on the page.")), 400
                text = validate_message(text, app.config["MAX_MESSAGE_CHARS"])
                result = content_analyzer.aggregate(
                    content_analyzer.analyze_extracted_text(text), extracted_text=text,
                    notice=content_analyzer.SCREENSHOT_NOTICE, scan_kind="screenshot",
                    ocr=_ocr_summary(extracted),
                    image={"format": fmt, "width": image.width, "height": image.height})
        except ocr_engine.OcrUnavailable as err:
            return jsonify(ok=False, error=str(err), ocr_status=ocr_engine.ocr_status(),
                           attempts=err.attempts), 503
        except model_loader.ModelUnavailable as err:
            return model_unavailable_response(err)
        except ValueError as err:
            raise ValidationError(str(err))
        except Exception:
            app.logger.exception("Screenshot analysis failed")
            return jsonify(ok=False, error="The screenshot could not be analysed because of an internal error."), 500
        language = result.get("language") or "unknown script"
        label = f"Screenshot OCR text ({len(text)} characters, {language})"
        return finish_scan("screenshot", label, result, content_analyzer.minimal_storage(result),
                           request_id=request_id)

    @app.post("/api/scan/qr")
    def api_scan_qr():
        check_csrf()
        request_id = clean_request_id(request.form.get("request_id"))
        f = request.files.get("image")
        data, fmt = read_image_upload(f)
        try:
            image = image_processor.load_image(data)
            detected = qr_detector.detect_qr(image, max_codes=app.config["MAX_QR_CODES"])
            qr_summary = {"found": detected["found"], "count": detected["count"],
                          "backends_available": detected["backends_available"],
                          "backends_used": detected["backends_used"], "notes": detected["notes"]}
            image_info = {"format": fmt, "width": image.width, "height": image.height}
            if not detected["found"]:
                result = content_analyzer.not_analysed_result(
                    "No readable QR code found", list(detected["notes"]),
                    notice=content_analyzer.QR_NOTICE, scan_kind="qr", qr=qr_summary, image=image_info)
                label = f"QR image ({fmt}, {image.width}x{image.height}) - no readable QR code"
                return finish_scan("qr", label, result, content_analyzer.minimal_storage(result),
                                   request_id=request_id)
            analyses = content_analyzer.analyze_qr_items(detected["items"])
            qr_items = [{"content": item["content"],
                         "kind": content_analyzer.classify_content(item["content"]),
                         "found_by": item["found_by"]} for item in detected["items"]]
            result = content_analyzer.aggregate(
                analyses, extracted_text="\n".join(item["content"] for item in detected["items"]),
                notice=content_analyzer.QR_NOTICE, scan_kind="qr", qr=qr_summary, qr_items=qr_items,
                image=image_info)
        except qr_detector.QrUnavailable as err:
            return jsonify(ok=False, error=str(err), qr_status=qr_detector.qr_status()), 503
        except model_loader.ModelUnavailable as err:
            return model_unavailable_response(err)
        except ValueError as err:
            raise ValidationError(str(err))
        except Exception:
            app.logger.exception("QR analysis failed")
            return jsonify(ok=False, error="The QR code could not be analysed because of an internal error."), 500
        return finish_scan("qr", _qr_history_label(result), result, content_analyzer.minimal_storage(result),
                           request_id=request_id)

    @app.get("/api/stats")
    def api_stats():
        return jsonify(db.get_stats())

    # ---------- error handling ----------
    def wants_json() -> bool:
        return request.path.startswith("/api/")

    @app.errorhandler(ValidationError)
    def handle_validation(err):
        return jsonify(ok=False, error=str(err)), 400

    @app.errorhandler(400)
    def handle_400(err):
        if wants_json():
            return jsonify(ok=False, error=getattr(err, "description", "Bad request.")), 400
        flash(getattr(err, "description", "Bad request."), "error")
        return redirect(url_for("dashboard"))

    @app.errorhandler(404)
    def handle_404(err):
        if wants_json():
            return jsonify(ok=False, error="Not found."), 404
        return render_template("error.html", code=404, message="The page you are looking for does not exist."), 404

    @app.errorhandler(405)
    def handle_405(err):
        if wants_json():
            return jsonify(ok=False, error="Method not allowed for this address."), 405
        return render_template("error.html", code=405, message="That action is not allowed on this page."), 405

    @app.errorhandler(413)
    def handle_413(err):
        msg = "The uploaded file is too large. Please use a smaller image (max 5 MB)."
        if wants_json():
            return jsonify(ok=False, error=msg), 413
        return render_template("error.html", code=413, message=msg), 413

    @app.errorhandler(500)
    def handle_500(err):
        app.logger.exception("Unhandled server error")
        if wants_json():
            return jsonify(ok=False, error="Something went wrong on the server. Please try again."), 500
        return render_template("error.html", code=500, message="Something went wrong on our side."), 500

    return app


if __name__ == "__main__":
    # Models start loading in the background; the website is usable immediately.
    create_app(preload_models=True).run(host="127.0.0.1", port=5000, debug=False, threaded=True)
