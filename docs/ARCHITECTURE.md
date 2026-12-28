# ScamShield AI - Architecture Documentation

**Project:** ScamShield AI - AI-Based Multilingual Scam Message and Malicious URL Detection System
**Final phase:** Phase 5 (final testing, security review, performance improvement, project finalization)

This document explains how the pieces of the project fit together. It is written for a beginner who
wants to understand or maintain the code.

---

## 1. High-level overview

ScamShield AI is a single-process Flask web application with a local SQLite database and local
AI/OCR/QR processing. Nothing is sent to any external service at scan time, and no submitted link
is ever opened.

```
+--------------------------------------------------------------------------+
|  Browser (HTML + CSS + JavaScript)                                       |
|  templates/*.html  +  static/js/main.js  +  static/css/style.css         |
|  static/js/vendor/chart.umd.js (local Chart.js)                          |
+------------------------------------+-------------------------------------+
                                     | HTTP (fetch / forms), CSRF token in
                                     | X-CSRF-Token header or hidden field
                                     v
+--------------------------------------------------------------------------+
|  Flask app  (app.py - create_app)                                        |
|                                                                          |
|  Page routes        /  /message  /url  /screenshot  /qr  /history        |
|                     /history/<id>  /about                                |
|  JSON APIs          /api/scan/message   /api/scan/url                    |
|                     /api/ocr/extract    /api/scan/screenshot             |
|                     /api/scan/qr        /api/stats                        |
|                     /api/models/status  /api/models/<key>/load           |
|                     /api/ocr/status                                      |
|  Form routes        /history/<id>/delete   /history/clear                |
|                                                                          |
|  Cross-cutting:  CSRF check, validation, security headers,               |
|                  error handlers (400/404/405/413/500),                   |
|                  request_id duplicate protection, minimal storage        |
+------+----------------+----------------+-----------------+---------------+
       |                |                |                 |
       v                v                v                 v
 services/         message_detector  url_detector     image_processor
 validators.py     services/         services/        ocr_engine.py
 guidance.py       detectors.py      detectors.py     qr_detector.py
 detectors.py            |                |                 |
                         v                v                 v
                   model_loader.py  model_loader.py   content_analyzer.py
                         |                |                 |
                         v                v                 v
                   Hugging Face     Hugging Face      message/url detectors
                   message model    URL model         (same two models)
                         \                /
                          v              v
                       SQLite database (database.py -> instance/scamshield.db)
```

---

## 2. Module responsibilities

| File | Responsibility |
|---|---|
| `app.py` | Creates the Flask app (`create_app`), registers page routes, JSON APIs, form routes, security helpers (CSRF, headers, upload validation, OCR engine validation), idempotency cache, error handlers. |
| `config.py` | Single `Config` class with all settings: limits, model IDs, cache folders, OCR/QR options, cookie flags. Reads an optional `.env` file and environment variables. |
| `database.py` | SQLite connection (`get_db`, `close_db`), schema creation/upgrade (`init_db`), queries: `save_scan`, `get_stats`, `get_recent`, `get_history`, `get_scan`, `delete_scan`, `clear_history`. |
| `model_loader.py` | Loads each Hugging Face model **once** in a background thread, keeps it in a registry with state (`not_loaded`, `loading`, `ready`, `error`), wraps it in `Classifier` (single tokenizer pass, CPU lock, softmax probabilities). Raises `ModelUnavailable` when a scan needs a model that is not ready. |
| `message_detector.py` | Turns message text into a website result: model prediction, confidence, probabilities, explanation, language, links found, rule-based indicators, guidance. |
| `url_detector.py` | Turns a URL string into a website result: model prediction, confidence, explanation, domain, rule-based URL-shape indicators, `url_opened: false`, guidance. Never opens the link. |
| `image_processor.py` | Loads uploaded image bytes with Pillow (format check, pixel-count limit), converts to RGB with white background, provides OpenCV preprocessing variants for OCR and QR variants, with a Pillow fallback when OpenCV is missing. |
| `ocr_engine.py` | Tesseract OCR (`pytesseract`, `eng+hin`) and EasyOCR (`en`+`hi`) with honest availability detection, cached engine info, attempt logging and friendly errors (`OcrUnavailable`). |
| `qr_detector.py` | OpenCV `QRCodeDetector` and pyzbar, over several image variants, duplicates merged, up to 5 QR codes, honest status (`QrUnavailable`). |
| `content_analyzer.py` | Decides which model analyses which part of screenshot/QR content: URL -> URL model, text -> message model, both -> separate analyses; combines them into one result (most serious verdict wins) and strips content for storage (`minimal_storage`). |
| `services/validators.py` | `validate_message`, `validate_url`, `validate_image` (size, format, dimensions, `Image.verify()`), all raising `ValidationError`. |
| `services/detectors.py` | Simple keyword and URL-shape helpers (language detection, warning signs). Clearly labelled as **not** AI. |
| `services/guidance.py` | Fixed recommended safety action/steps/note for each verdict and scan kind. Clearly labelled as **not** produced by the model. |
| `check_models.py`, `check_engines.py` | Command-line diagnostics for the models and for OCR/QR engines. |
| `init_db.py` | Creates the database file/tables. |

---

## 3. Request flows

### 3.1 Message scan (`POST /api/scan/message`)
1. `check_csrf()` compares the `X-CSRF-Token` header with the session token.
2. `validate_message` checks type and length (4-5000 characters).
3. `message_detector.analyze_message` gets the ready classifier from `model_loader`.
4. `Classifier.predict` tokenizes once, truncates to the model limit (<= 512 tokens), runs the
   model on CPU under a lock, applies softmax.
5. The highest-probability label is mapped (`fraud` -> scam, `spam` -> suspicious,
   `legitimate` -> safe); rule-based indicators, language detection and guidance are added.
6. `finish_scan` saves a **minimal** row (label `Message (N characters, language)`, verdict,
   confidence, model prediction/ID, minimal details) and returns JSON.

### 3.2 URL scan (`POST /api/scan/url`)
Same as 3.1, using `validate_url` (4-2048 characters, must be a valid http/https or `www.` link)
and `url_detector.analyze_url`. Only the domain is stored. `url_opened` is always `false`.

### 3.3 Screenshot scan (two steps)
1. `POST /api/ocr/extract` (multipart `image`, optional `engine`):
   - `read_image_upload` validates size (5 MB), format (PNG/JPEG/WEBP), pixel count
     (25,000,000) and image integrity.
   - `clean_ocr_engine` validates the engine name (`auto`, `tesseract`, `easyocr`) -> HTTP 400
     otherwise.
   - `image_processor.load_image` rebuilds the image in memory.
   - `ocr_engine.extract_text` runs OCR and returns text + metadata.
   - Nothing is saved to history.
2. `POST /api/scan/screenshot` (JSON `{"text": ..., "ocr": {...}}`):
   - `content_analyzer.analyze_extracted_text` extracts links (max 3), runs the message model on
     the text and the URL model on each link separately.
   - `content_analyzer.aggregate` picks the most serious verdict as the overall result.
   - Stored: label `Screenshot OCR text (N characters, language)`, whitelisted OCR metadata
     (`engine_used`, `languages_used`, `languages_missing`), analyses without content.
   - A multipart `image` upload is also accepted (one-step API use: server runs OCR first).

### 3.4 QR scan (`POST /api/scan/qr`)
1. CSRF check, upload validation, `image_processor.load_image`.
2. `qr_detector.detect_qr` tries OpenCV then pyzbar over image variants.
3. No QR found -> `content_analyzer.not_analysed_result` (verdict `not_analyzed`, guidance,
   reasons) - still saved with a clear label.
4. Found -> `content_analyzer.analyze_qr_items`: each item is classified as URL or text and sent to
   the right model; results are combined.
5. Stored label: `QR link: <domain>`, `QR text (N characters)` or a combination - never the
   payload itself.

### 3.5 Dashboard and history
- `GET /` -> `db.get_stats()` + `db.get_recent(6)` -> rendered cards + JSON for Chart.js.
- `GET /api/stats` -> the same statistics with `Cache-Control: no-store`; the dashboard polls it
  every 15 seconds while visible and after every saved scan.
- `GET /history` -> `db.get_history(page, 10, type, verdict, search)`; unknown filter values are
  ignored.
- `GET /history/<id>` -> one row + parsed details (defensively), rendered in `scan_detail.html`.
- `POST /history/<id>/delete` and `POST /history/clear` -> CSRF checked, confirmation in the UI,
  flash message, redirect only to `/history` or `/history?...`.

---

## 4. Model loading life cycle

`model_loader.py` keeps a registry `{key: ModelHandle}` where `key` is `message` or `url`.

```
not_loaded --ensure_loading()--> loading --success--> ready
                                     |
                                     +--failure--> error --retry=True--> loading
```

- `create_app(preload_models=True)` (used by `python app.py`) starts loading both models in
  background threads, so pages respond immediately.
- `configure(cache_dir, specs)` keeps an already loaded model if its model ID did not change.
- `get_classifier(key)` returns the ready `Classifier` or raises `ModelUnavailable(state)`, which
  the API converts to HTTP 503 with `model_state`. There is no fake fallback.
- Labels are validated against the expected set (`fraud/spam/legitimate` and
  `phishing/legitimate`); an unexpected label set raises `ModelLabelError` instead of guessing.
- `Classifier.predict` holds `_predict_lock` while running the model on CPU, tokenizes once and
  slices the first `max_tokens` tokens.

---

## 5. Security architecture

| Control | Where |
|---|---|
| CSRF token per session (`secrets.token_hex`), constant-time compare | `app.py: csrf_token`, `check_csrf`; `base.html` meta tag; `main.js` sends `X-CSRF-Token` |
| Session cookie `HttpOnly`, `SameSite=Lax`, optional `Secure` (`SCAMSHIELD_COOKIE_SECURE=1`) | `config.py` |
| Security headers: CSP (`default-src 'self'`), `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/` | `app.py: security_headers` |
| No inline scripts or inline event handlers (CSP compatible) | `templates/*.html`, `static/js/main.js` |
| Input validation (type, length, URL shape, image format/size/pixels) | `services/validators.py`, `app.py: read_image_upload`, `clean_ocr_engine` |
| Decompression-bomb protection before pixel decode | `services/validators.py`, `image_processor.py` |
| Uploads handled in memory only; filename never used as a path | `app.py` upload routes |
| SQL injection prevention: parameterised queries, LIKE wildcard escaping | `database.py` |
| XSS prevention: Jinja autoescaping, no `|safe` on user data | `templates/` |
| Open redirect prevention: `next` only allowed for `/history` or `/history?...`, no backslash/CR/LF | `app.py: history_delete` |
| Error responses never expose internals (JSON for `/api/*`, friendly HTML page otherwise) | `app.py` error handlers 400/404/405/413/500 |
| Privacy: minimal storage, no message text / OCR text / URL path / image saved | `app.py: minimal_details`, `content_analyzer.minimal_storage` |
| No outbound requests to submitted links at scan time | `url_detector.py`, `content_analyzer.py`, `qr_detector.py` |
| Secrets: no hardcoded keys; `SCAMSHIELD_SECRET_KEY` env or generated `instance/secret_key.txt` | `config.py` |
| Limits: `MAX_CONTENT_LENGTH` 6 MB, `MAX_IMAGE_BYTES` 5 MB, `MAX_IMAGE_PIXELS` 25M, message 5000, URL 2048 | `config.py` |

Note: the dashboard page embeds the statistics JSON in a `<script type="application/json">` data
block (not executable script) so the CSP does not need `unsafe-inline`.

---

## 6. Performance design

- Models are loaded **once** and reused for every scan (registry in `model_loader.py`).
- Loading runs in daemon background threads so pages never wait for a download.
- `Classifier.predict` tokenizes once (no double tokenizer call) and runs under a lock on CPU.
- Tesseract detection info is cached (`_tess_cache`); EasyOCR reader is created once and cached
  (`_easy["reader"]`), with an initialisation lock and an inference lock.
- Image pixel count is checked before decoding pixels.
- SQLite: indexes on `created_at`, `scan_type`, `verdict`; connection `timeout=10`
  (`busy_timeout` 10000 ms); dashboard recent list selects only 5 small columns.
- `/api/stats` is `Cache-Control: no-store`; the dashboard refreshes in place without reloading.
- Chart.js is served locally (no CDN request), and the whole frontend is plain CSS/JS.
- If one model, OCR engine or QR decoder is unavailable the rest of the app keeps working and the
  missing part reports a clear error.

---

## 7. Error handling strategy

- `ValidationError` -> HTTP 400 JSON `{"ok": false, "error": "..."}`.
- `ModelUnavailable` -> HTTP 503 JSON with `model_state`.
- `OcrUnavailable` -> HTTP 503 JSON with `ocr_status` and `attempts`.
- `QrUnavailable` -> HTTP 503 JSON with `qr_status`.
- Unexpected exceptions inside scan routes are logged and return a generic HTTP 500 message.
- 404/405/413/500 handlers return JSON for `/api/*` paths and the friendly `error.html` page for
  normal pages.
- The frontend (`main.js`) shows the server's error message in the result panel; it never
  fabricates a result.

---

## 8. Frontend structure

- `templates/base.html`: sidebar navigation, top bar with phase badge, CSRF meta tag, flash
  messages, script include.
- `templates/partials/_macros.html`: reusable result/analysis/verdict rendering macros.
- Scanner pages (`message_scanner.html`, `url_scanner.html`, `screenshot_scanner.html`,
  `qr_scanner.html`): form + status banner + result area.
- `dashboard.html`: 8 statistic cards, 3 Chart.js canvases, recent activity table, stats JSON data
  block.
- `history.html`: search/filter form, table, pagination, delete/clear forms.
- `scan_detail.html`: full detail view of one scan.
- `static/js/main.js`: one script for all pages - upload drag & drop, preview, OCR review step,
  API calls with CSRF token and `request_id`, result rendering, charts, live stats, delete
  confirmations, mobile menu (with `aria-expanded` and Escape-to-close).
- `static/css/style.css`: navy blue / white / green theme, responsive breakpoints (desktop,
  laptop, tablet, mobile) and `prefers-reduced-motion` support.

---

## 9. Database schema

```sql
CREATE TABLE IF NOT EXISTS scans (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_type        TEXT NOT NULL CHECK (scan_type IN ('message','url','screenshot','qr')),
    input_text       TEXT NOT NULL,
    verdict          TEXT NOT NULL CHECK (verdict IN ('safe','suspicious','scam','not_analyzed')),
    summary          TEXT NOT NULL,
    details_json     TEXT NOT NULL DEFAULT '{}',
    is_demo          INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL,
    confidence       REAL,
    model_prediction TEXT,
    model_id         TEXT
);
CREATE INDEX IF NOT EXISTS idx_scans_created ON scans (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_scans_type ON scans (scan_type);
CREATE INDEX IF NOT EXISTS idx_scans_verdict ON scans (verdict);
```

`init_db` also adds the Phase 2 columns to old databases if they are missing.

---

## 10. Configuration reference

All settings live in `config.py` (`Config` class). Common overrides (environment variable or
`.env` file, see `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `SCAMSHIELD_SECRET_KEY` | generated file `instance/secret_key.txt` | Flask session/CSRF secret |
| `SCAMSHIELD_MESSAGE_MODEL` | `Horizon-Labs/phishing-scam-detector-base` | Message model ID |
| `SCAMSHIELD_URL_MODEL` | `songhieng/TinyBERT-URL-Detection-1.0` | URL model ID |
| `SCAMSHIELD_MODEL_CACHE` | `<project>/model_cache` | Hugging Face cache folder |
| `SCAMSHIELD_OCR_ENGINE` | `auto` | Default OCR engine (`auto`, `tesseract`, `easyocr`) |
| `SCAMSHIELD_TESSERACT_CMD` | auto-detected | Path to `tesseract.exe` |
| `SCAMSHIELD_TESSDATA_PREFIX` | Tesseract's own tessdata | Folder with `*.traineddata` |
| `SCAMSHIELD_EASYOCR_MODELS` | `<project>/model_cache/easyocr` | EasyOCR model folder |
| `SCAMSHIELD_COOKIE_SECURE` | unset | `1` when served over HTTPS |
| `SCAMSHIELD_RUN_LIVE_TESTS` | unset | `1` enables live model/OCR tests |

---

## 11. Testing architecture

- Tests live in `tests/` and are written as `unittest.TestCase` classes; `pytest.ini` is
  configured so `pytest` discovers them (class names end with `Tests` or `Test`).
- `test_app.py` provides the `Base` test class, in-memory/temp SQLite database, `FakeClassifier`
  and sample probabilities. `test_phase3.py`, `test_phase4.py` and `test_phase5.py` build on it.
- Offline tests use `FakeClassifier` instead of real Hugging Face models, and mock OCR/QR where
  only the output shape matters.
- Real-engine tests (OpenCV/pyzbar, Tesseract) run when installed and skip with a reason when not.
- `test_live_models.py` and `test_live_phase3.py` use the real models and real EasyOCR; they are
  skipped unless `SCAMSHIELD_RUN_LIVE_TESTS=1`.

---

## 12. Extension points

- **New language or engine:** extend `ocr_engine.py` (`ENGINES`, language tuples in `config.py`)
  and the UI select; the API already validates the engine name.
- **New model:** add a `ModelSpec` and a small detector module; register it in `create_app`'s
  `model_loader.configure(...)` list.
- **New scan type:** add it to `SCAN_TYPES`/`VERDICTS` in `database.py`, `TYPE_LABELS` in
  `app.py`, guidance in `services/guidance.py`, schema `CHECK` constraints and history filters.
- **New page:** add to `PAGES` in `app.py`, create a template extending `base.html`, and add a
  route.
