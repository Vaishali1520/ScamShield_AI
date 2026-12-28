# Testing Guide (Phase 1 + Phase 2 + Phase 3 + Phase 4 + Phase 5)

This guide explains how to test every scanner, including the Phase 3 Screenshot OCR and QR code
detection, with the safe sample files in `tests\assets`, the Phase 4 dashboard, analytics,
scan history and detail pages, and the Phase 5 security, validation and workflow checks.

All samples use made-up text and reserved example domains (`example.com`,
`login-verify.example.com`, `kyc-update.example.com`). They are safe to use, and ScamShield AI
never opens any link anyway.

---

## 1. Automated tests (offline, fast)

From the project folder in the virtual environment created by `setup.bat`:

```bat
venv\Scripts\activate
python -m pytest
```

or, without pytest:

```bat
python -m unittest discover -s tests -v
```

What runs:
- **`tests/test_app.py`** - pages, CSRF, validation, message and URL label mapping, confidence
  pass-through, English/Hindi/mixed samples, model-unavailable behaviour, partial failure,
  database minimal storage, Phase 1 -> Phase 2 database upgrade, HTML escaping, invalid image
  rejection for every upload endpoint.
- **`tests/test_phase3.py`** - Phase 3:
  - *Content analysis*: link vs text classification, separate analyses for text + link, overall
    result = most serious, minimal storage strips OCR text and QR payloads.
  - *Screenshot API*: `/api/ocr/extract` returns text + metadata and saves nothing; engine choice
    forwarded; OCR unavailable -> 503 with `ocr_status`; reviewed text scanned with both models;
    URL-only text uses only the URL model; validation; one-step multipart fallback; empty OCR text
    reported (not invented); model unavailable -> 503 and nothing saved.
  - *QR API (real decoders)*: URL QR, text QR, two-QR image, image without QR code, each decoder
    on its own, invalid/oversized images, CSRF; history stores only domain or text length.
  - *QR API plumbing (decoder mocked)*: link + text analysed separately, no decoder -> 503,
    URL model unavailable -> 503.
  - *OCR engine logic (engines mocked)*: auto prefers Tesseract, falls back to EasyOCR, records
    failed attempts, empty text handling, no engine -> `OcrUnavailable`, forced engine is never
    swapped, EasyOCR line grouping/provenance/friendly errors.
  - *Image processor*: PNG/JPG/WEBP loading, invalid bytes, transparency flattening, OpenCV
    preprocessing variants, dark/small screenshot inversion + upscaling, QR variants.
  - *Real engines*: QR decoding with OpenCV/pyzbar on all QR samples; **real Tesseract OCR** on
    English, Hindi and mixed screenshots; simulated missing Hindi data is reported honestly.
  - *UI markup*: upload, drag-and-drop dropzone, preview, OCR review, scan buttons, result panel
    and About page links exist on the pages.
- **`tests/test_phase4.py`** - Phase 4:
  - *Dashboard*: the 8 statistic cards and 3 Chart.js canvases exist, Chart.js is served locally
    before `main.js`, statistics come from real SQLite rows (including a scan seeded for
    yesterday), and `/api/stats` updates after a new scan.
  - *History*: required columns and controls, search by domain / `#id` / model / type / verdict,
    `%` and `_` matched literally, combined type + verdict + search filters, pagination keeps the
    search and filters.
  - *Scan detail*: model output, rule-based indicators, explanation and recommended action shown
    separately; stored message/link content never appears; legacy/unparseable rows still render;
    HTML is escaped; unknown scan -> 404.
  - *Delete*: CSRF required, single delete removes only that row, `next` cannot redirect to
    another site, unknown scan shows a friendly message, clear all removes every row.
  - *Recommended action*: guidance for every verdict and scan kind, clearly labelled as not
    produced by the AI model, kept in minimal storage without any content.
  - *Duplicate protection*: the same `request_id` returns the same `scan_id` and saves one row;
    invalid `request_id` values are ignored.
- **`tests/test_phase5.py`** - Phase 5:
  - *Security headers and cookies*: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
    `Referrer-Policy`, `Permissions-Policy`, CSP without `unsafe-inline`, `Cache-Control: no-store`
    on `/api/*`, session cookie `HttpOnly` + `SameSite=Lax`.
  - *Pages and errors*: no inline scripts or inline event handlers on any page; 404, 405 and
    error responses never leak tracebacks or internal details (JSON for `/api/*`, error page for
    normal pages).
  - *CSRF and redirects*: CSRF enforced for JSON APIs and forms; invalid history filters are
    ignored (not echoed); the delete `next` redirect only allows `/history` or `/history?...`.
  - *Input validation*: oversized image (400), request over the hard limit (413 JSON), huge image
    dimensions and a real decompression-bomb PNG rejected before decoding, path-traversal filename
    handled in memory only, invalid JSON types, message 5000 / URL 2048 boundaries, unknown OCR
    engine rejected with 400 before OCR runs, invalid scan IDs 404.
  - *No-network safety*: URL, screenshot-text and QR scans never open links (socket connect is
    blocked in the test); only domains and character counts are stored - never tokens, paths or QR
    text.
  - *Database*: required indexes exist, `get_recent` reads only 5 columns, SQL injection attempts
    in search/filters are harmless, `busy_timeout` is 10000 ms.
  - *Inference helpers*: single tokenizer pass + truncation with a tiny fake tokenizer/model, CPU
    lock exists, an unchanged model ID keeps the ready model.
  - *All four workflows end to end* with mocked inference: stats, history, detail pages, dashboard
    counters and clear-all history.

Notes:
- The API tests use `FakeClassifier` (inside `tests\` only) instead of the real Hugging Face
  models, so they run offline in a few seconds. The app itself never uses it.
- Real-engine tests are **skipped honestly** when that engine is not installed:
  - no OpenCV/pyzbar -> QR engine tests are skipped with a reason; QR tests that can use a mocked
    decoder still run.
  - no Tesseract -> Tesseract tests are skipped.
  - Tesseract without `hin.traineddata` -> Hindi and mixed screenshot tests are skipped; all
    other Tesseract tests still run.
- Expected result on a fully set up PC: `146 passed, 11 skipped` with pytest
  (`Ran 157 tests ... OK (skipped=11)` with unittest) - the 11 skipped are the live tests below.

---

## 2. Engine check script (real OCR + QR on the sample images)

```bat
check_engines.bat
```
or
```bat
venv\Scripts\activate
python check_engines.py
```

It prints:
1. OCR status (`/api/ocr/status` content): Tesseract version/path/languages, EasyOCR installed /
   ready / state, OpenCV version.
2. QR status: OpenCV QRCodeDetector and pyzbar availability.
3. Real QR decoding of the 4 QR samples (found count, decoders used, payloads).
4. Real Tesseract OCR of the 3 screenshots (if Tesseract is installed).
5. Real EasyOCR OCR of the 3 screenshots (if EasyOCR is installed; the first run downloads its
   models and can take a few minutes).

Exit code `0` = OCR and QR engines ran OK. It also lists warnings (for example EasyOCR sometimes
misreads characters in a URL - that is normal OCR behaviour and the reason the app has a review
step). It fails (exit code `1`) if no QR decoder works, no OCR engine works, or a sample gives no
text at all when it should.

---

## 3. Live tests with the real AI models (needs internet once)

The automated suite replaces the Phase 2 Hugging Face models with fakes. To test with the real
models and the real Phase 3 pipeline:

```bat
venv\Scripts\activate
python check_models.py
set SCAMSHIELD_RUN_LIVE_TESTS=1
python -m unittest tests.test_live_models -v
python -m unittest tests.test_live_phase3 -v
```

- `tests.test_live_models` checks the two Hugging Face models (structure, probabilities sum to 1,
  prediction = highest probability, confidence = that probability).
- `tests.test_live_phase3` checks:
  - real EasyOCR on English, Hindi and mixed screenshots (`en` + `hi` reader);
  - QR samples through the Flask API with the real models: link -> URL model, text -> message
    model, two QR codes -> two separate analyses, no QR -> not analysed;
  - Screenshot Scanner: real OCR (`/api/ocr/extract`) -> reviewed text -> real models, and the
    one-step multipart path;
  - `/api/ocr/status` honesty (EasyOCR `ready` only when its state is `ready`).
- The first run downloads the models into `model_cache/` (ignored by git). Later runs
  work offline (set `HF_HUB_OFFLINE=1` for the Hugging Face models).
- These tests check the **shape and sanity** of real outputs, not fixed verdicts - AI models can
  be wrong.

---

## 4. Sample images (`tests\assets`)

| File | What it shows | Expected behaviour |
|---|---|---|
| `screenshot_en.png`, `screenshot_en.jpg` | English scam-style bank SMS: "URGENT: Your bank account will be blocked today. Update your KYC immediately at http://kyc-update.example.com/verify" | OCR extracts the text; after review, the message model checks the text and the URL model checks `http://kyc-update.example.com/verify` separately (2 analyses). Links stay unopened. |
| `screenshot_hi.png`, `screenshot_hi.jpg` | Hindi: "आपका बैंक खाता आज बंद हो जाएगा। तुरंत केवाईसी अपडेट करें और ओटीपी साझा करें।" | With Hindi support (Tesseract `hin` or EasyOCR `hi`) Devanagari text is extracted (message model only, no link). Without `hin`, the app reports the missing language data honestly and extracts English only. |
| `screenshot_mixed.png`, `screenshot_mixed.webp` | Mixed Hindi-English: "आपका KYC अपडेट नहीं है, खाता जल्द बंद होगा। / URGENT: Update KYC today at / http://kyc-update.example.com/verify" | Both scripts extracted in one pass; message model + URL model (2 analyses). EasyOCR may misread the URL characters - review and correct before scanning. |
| `qr_url.png` | QR code containing `https://login-verify.example.com/account` | 1 QR code, kind `url`, only the URL model is called. History: `QR link: login-verify.example.com` (no path). `url_opened: false`. |
| `qr_text.png` | QR code containing "Your OTP is 123456. Do not share it with anyone." | 1 QR code, kind `text`, only the message model is called. History: `QR text (48 characters)` (no content). |
| `qr_multi.png` | Two QR codes in one image (the URL QR and the text QR) | 2 QR codes detected; one text analysis + one URL analysis; the overall result is the most serious one; both are shown as separate cards. |
| `no_qr.png` | Plain text image with no QR code | QR Scanner: 200 with verdict "Not analysed", label "No readable QR code found", reasons shown, no model called, saved as not analysed. |
| Any non-image file renamed to `.png` (e.g. a `.txt`), a GIF, or an image over 5 MB | Invalid upload | Rejected with HTTP 400 and a clear message (PNG, JPG/JPEG or WEBP, max 5 MB). Nothing is saved to history. |

Note: the sample images are **not** photos of real messages or real QR codes pointing to live
sites. The domains use `example.com`, which is reserved for documentation.

### Regenerating the sample images (optional)

The images are already included in the `tests\assets` folder. To rebuild them:

```bat
venv\Scripts\activate
rem 1) English screenshot, no-QR image, the three QR images, and JPG/WEBP copies of hi/mixed:
python tests\make_sample_images.py
```
`tests\make_sample_images.py` creates the English screenshot PNG/JPG, `no_qr.png`, `qr_url.png`,
`qr_text.png`, `qr_multi.png` and converts the existing Hindi/mixed PNGs to JPG/WEBP.

The Hindi and mixed PNGs are drawn with proper Devanagari shaping by a Windows PowerShell (WPF)
script:

```powershell
powershell -ExecutionPolicy Bypass -File tests\make_sample_images.ps1
```
Run that first (it needs the Windows "Nirmala UI" font), then run `make_sample_images.py`. The
script is ASCII-only and uses `\uXXXX` escapes for the Hindi text so it works on any Windows
code page.

---

## 5. Manual test checklist (website)

Start the app with `run.bat` and open <http://127.0.0.1:5000>.

### A. Screenshot Scanner (`/screenshot`)
1. The engine status banner shows Tesseract (with installed languages) and EasyOCR (installed /
   ready / state). If Hindi data is missing a warning is shown. Use **Re-check** after installing.
2. **Drag and drop** `tests\assets\screenshot_en.png` onto the dropzone (also test clicking the
   dropzone to choose a file). The file name and an **image preview** appear before any analysis.
3. Click **Extract text (OCR)**. An OCR processing indicator is shown; then Step 2 appears with:
   - extracted text in an editable textarea (English, Hindi or mixed);
   - metadata: engine used, languages used, missing language data, OCR confidence, image size,
     prepared image variant, notes.
4. Edit the text if needed (for example fix an OCR error in a URL), then click
   **Scan extracted text**. The result panel shows:
   - the original screenshot, the reviewed OCR text, the detection result, confidence score,
     probabilities, explanation and important suspicious indicators (labelled as not from the AI
     model);
   - **Separate analyses**: one card for the text (message model) and one for each link (URL
     model), each with its own verdict, confidence and `Link opened? No - never opened`.
5. Try `screenshot_en.jpg` (JPG) and `screenshot_mixed.webp` (WEBP) to confirm all formats work.
6. Try the Hindi screenshot: with `hin` installed you should see Devanagari text and
   "Languages used: eng, hin". If `hin` is not installed the page must say it is missing.
7. Select **EasyOCR** in the OCR engine dropdown and extract again (first run can take a while;
   the status banner shows EasyOCR starting). Select **Tesseract OCR** to force Tesseract.
8. Try an invalid file (rename a `.txt` to `.png`), a GIF and a file over 5 MB: a clear error is
   shown and nothing is added to history.
9. Check that the URL in the extracted text is **never opened**: the result says it was not
   opened and no new browser tab/tab request to `example.com` is made.
10. A blank/white image: the page reports that no readable text was found; no fake result appears.

### B. QR Scanner (`/qr`)
1. The engine status banner lists OpenCV QRCodeDetector and pyzbar. If neither works, the page
   says no QR decoder is available (and scanning returns a clear error).
2. Drag and drop `qr_url.png` (or choose it). Preview appears. Click **Scan QR code**.
   - Result: original image, extracted QR content
     `https://login-verify.example.com/account`, kind LINK, one analysis from the URL model,
     confidence, explanation, indicators, "Link opened? No - never opened".
   - History row: type QR Code, label starts with `QR link: login-verify.example.com` (no path).
3. Scan `qr_text.png`: extracted content is the OTP text, kind TEXT, analysed by the message
   model only; history shows `QR text (48 characters)`.
4. Scan `qr_multi.png`: 2 QR codes detected, "Extracted QR content (2 QR codes)", two separate
   analysis cards with the most serious one marked "Overall result".
5. Scan `no_qr.png`: result is "Not analysed" with label "No readable QR code found" and reasons;
   no analysis cards, no model warning.
6. Try an invalid file / GIF / oversized file: HTTP 400 style error message shown, nothing saved.
7. Scan History (`/history`): the new screenshot/QR rows show type, result, confidence and time.
   Filter by type "Screenshot" or "QR Code". Confirm no OCR text, QR text or URL path/query is
   stored (only labels like `QR link: <domain>` / `QR text (N characters)`).
8. Dashboard (`/`): the statistics and chart include the new scans.

### C. Dashboard, charts and scan history (Phase 4)
1. Complete a message scan, a URL scan, a screenshot scan and a QR scan. On the Dashboard (`/`)
   check that Total Scans, Likely Safe / Suspicious / Potential Scam and Message / URL / Screenshot /
   QR Code counts include the new scans (no hardcoded numbers).
2. Check the three charts: **Detection Result Distribution** (doughnut), **Scan Type
   Distribution** (bar) and **Daily Scanning Activity** (last 7 days, bar). The counts match the
   cards. Open DevTools -> Network: `js/vendor/chart.umd.js` is loaded from the app itself and
   `/api/stats` returns `Cache-Control: no-store`.
3. Open the Dashboard in one tab, add a new scan in another tab, return to the Dashboard: the
   numbers and charts update (also every 15 seconds while the tab is visible).
4. On Scan History (`/history`) check the columns: Scan ID, Scan type, Input, Detection result,
   Confidence score, Date and time, Actions.
5. Search for a domain (`login-verify`), a scan ID (`#3`), a model prediction (`phishing`) and a
   type (`qr`). Search for `%` -> no scans found (wildcards are literal).
6. Filter by Scan type and Detection result, combine with a search, then change pages: the
   search/filters stay applied.
7. Click **View** on a row. The detail page shows the final category, **Original AI model
   prediction**, **Confidence score**, **Important suspicious indicators** (labelled as rule-based),
   the short explanation and the **Recommended safety action** (labelled as not produced by the AI
   model). For URL scans it says `Link opened? No - never opened`. No message text, OCR text or URL
   path/query is shown.
8. Click **Delete** on a row and confirm: only that row is removed and a flash message appears.
   Click **Clear all history** and confirm: every row is removed (Cancel keeps them).
9. Scan the same message twice quickly with the browser Network tab throttled: only one history
   row is saved (same `request_id`).
10. Resize the browser window to a phone width: the sidebar collapses and cards, charts and the
    history table stay usable.

### D. Error / honesty checks
- Stop the internet and clear `model_cache` -> Message/URL/Screenshot/QR pages show the model
  load error with a **Try again** button; no fake verdict is shown.
- Simulate missing OCR: select an engine that is not installed (for example rename/point
  `SCAMSHIELD_TESSERACT_CMD` to a wrong path on a PC without EasyOCR, or on a PC with only
  Tesseract select EasyOCR after uninstalling easyocr) -> the page shows the 503 error with the
  reason and the engine status; nothing is saved to history.
- Check `/api/ocr/status` in the browser: `ocr.available` is true only if Tesseract is really
  available or EasyOCR is installed; `easyocr.ready` is true only after its reader initialised;
  `qr.available` is true only if OpenCV or pyzbar really works.
- Visit `/history/99999`: a friendly 404 page is shown (no traceback or internal details).

### E. Phase 5 security, performance and responsive checks
1. Open DevTools -> Console on every page (Dashboard, Message, URL, Screenshot, QR, History,
   Detail, About): there must be **no JavaScript errors**.
2. DevTools -> Network: all requests go to `127.0.0.1:5000` only (no external CDN requests);
   `/api/*` responses carry `Cache-Control: no-store`.
3. Upload a file over 5 MB, a huge-dimension image and a `.txt` renamed to `.png`: each is
   rejected with a clear message and nothing is added to history (400/413).
4. Send a message longer than 5000 characters and a URL longer than 2048 characters: rejected
   with a clear validation message.
5. Open `/history?type=abc&verdict=xyz`: the page still shows the scans and the bad filter values
   are not echoed back.
6. Message Scanner and URL Scanner: after the models show "ready", the result panel shows the real
   confidence score and probabilities. While a model is still loading, a clear "loading" message
   appears (no fake result).
7. Responsive check - resize the browser window (or use DevTools device toolbar) at about 1280 px
   (desktop), 1024 px (laptop), 768 px (tablet) and 375 px (mobile):
   - the sidebar collapses into the menu button and the menu opens/closes (Escape also closes it);
   - dashboard cards stack neatly and the three charts stay readable;
   - scanner forms, upload dropzones and result cards fit the screen without horizontal scrolling;
   - the history table stays usable (scrolls inside its card) and buttons remain clickable;
   - the navy blue / white / green theme is unchanged.
8. Check `GET /api/models/status`: both models report `state: ready` after loading; a model that
   fails reports `state: error` with a friendly message and the other model keeps working.
9. Check `GET /api/ocr/status`: values match what is really installed (no engine ever claims to be
   ready when it is not).

---

## 6. Common test problems

| Symptom | Cause / fix |
|---|---|
| `pytest` is not recognised | Run `venv\Scripts\activate` first, or install it with `pip install pytest` (it is already in `requirements.txt`), or use `python -m unittest discover -s tests -v`. |
| `ModuleNotFoundError: No module named 'flask'` (or `cv2`, `pyzbar`, `pytesseract`) | Run the commands from the project folder with the venv active (`venv\Scripts\activate`), or run `setup.bat`. |
| QR tests skipped | Neither OpenCV nor pyzbar is usable. Run `setup.bat` / `check_engines.bat` and see `docs/QR_SETUP.md`. |
| Tesseract tests skipped | Tesseract is not installed or not found. See `docs/TESSERACT_SETUP.md`. |
| Hindi tests skipped | `hin.traineddata` is not in the tessdata folder. See `docs/TESSERACT_SETUP.md` section 2. |
| EasyOCR tests take minutes / fail offline | The first EasyOCR run downloads models. Connect once, or use Tesseract only. |
| Live tests fail with a download error | Internet is needed on the first run for the Hugging Face models. Check the connection and retry. |
| Devanagari text looks garbled in the Command Prompt | Console encoding only. Run `chcp 65001` first, or read the same text in the website's review box. |
