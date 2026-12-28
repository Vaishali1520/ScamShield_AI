# ScamShield AI

**AI-Based Multilingual Scam Message and Malicious URL Detection System**

*Detect. Verify. Stay Protected.*

Final build: **Phase 5** (final testing, bug fixing, security review, performance improvement and project finalization).

---

## 1. Project Title

**ScamShield AI - AI-Based Multilingual Scam Message and Malicious URL Detection System**

A web application (built with Python and Flask) that checks suspicious SMS, WhatsApp and email
messages, web links, screenshots and QR codes **before** you trust them. It uses real Hugging Face
AI models, OCR (Tesseract and EasyOCR) and local QR decoding, then shows the result on a live
dashboard with charts, a searchable scan history and detail pages.

---

## 2. Project Introduction

Scam messages and fake links arrive every day - fake bank alerts, KYC updates, lottery messages,
OTP requests and look-alike websites. Many of them are written in English, Hindi or a mix of both
(Hinglish). Most people cannot tell which message is safe and which one is a scam.

ScamShield AI is a beginner-friendly tool that helps a user check such content:

- The user pastes a suspicious message or link, or uploads a screenshot or QR code image.
- The app analyses the content with real AI models and shows a simple result:
  **Likely Safe**, **Suspicious** or **Potential Scam**, together with the model's confidence score
  and a short explanation.
- The result is saved in a local database so the user can see statistics on a dashboard and
  manage their scan history.
- The app never opens or visits any link. Uploaded images are never saved to disk. Messages and
  OCR text are never stored - only small, non-personal details are saved.

The project was built in five phases:

| Phase | What was built |
|---|---|
| Phase 1 | Project foundation: Flask app, pages, database, validation, CSRF protection |
| Phase 2 | Real Hugging Face AI models for messages and URLs |
| Phase 3 | Screenshot OCR (Tesseract + EasyOCR + OpenCV) and QR code scanning (OpenCV + pyzbar) |
| Phase 4 | Dashboard with charts, searchable scan history, detail pages, safety advice |
| Phase 5 | Final testing, bug fixing, security review, performance improvements, documentation and project finalization |

---

## 3. Problem Statement

1. Scam messages are growing in number and are getting harder to recognise.
2. Most existing tools only support English and do not handle Hindi or mixed Hindi-English text well.
3. Users cannot easily check an unknown web link without opening it (which is already dangerous).
4. Screenshots and QR codes are common ways to deliver scam content, and people often cannot copy
   the text from them to check it.
5. There is no simple, local, easy-to-use tool that combines message analysis, link analysis,
   screenshot OCR and QR scanning in one place and shows clear statistics.

---

## 4. Project Objectives

1. Detect scam, spam and legitimate text messages in English, Hindi and mixed Hindi-English using
   a real AI model.
2. Detect phishing (malicious) and legitimate URLs using a real AI model, **without ever opening
   the link**.
3. Extract text from screenshots using OCR (Tesseract and/or EasyOCR after OpenCV preprocessing),
   let the user review the text, then analyse it.
4. Decode QR codes locally (OpenCV QRCodeDetector and pyzbar) and classify the content (link or
   text).
5. Store scan results safely in SQLite with minimal personal data.
6. Show a dashboard with live statistics and charts, plus a searchable scan history with detail
   pages.
7. Follow good security practices: input validation, CSRF protection, security headers, safe file
   uploads, safe database queries and safe redirects.
8. Be honest: never show fake results, never hide errors, and clearly separate AI output from
   rule-based advice.
9. Provide clear documentation so a beginner can install, run, test and demonstrate the project.

---

## 5. Main Features

### A. Message Scanner (`/message`)
- Paste a message or upload a text file (TXT).
- Works for English, Hindi and mixed Hindi-English messages.
- Uses the real model `Horizon-Labs/phishing-scam-detector-base`.
- Shows the result, confidence score, probabilities, explanation, language, rule-based warning
  signs and recommended safety action.

### B. URL Scanner (`/url`)
- Paste a web link and check it.
- Uses the real model `songhieng/TinyBERT-URL-Detection-1.0`.
- Shows the result, confidence score, probabilities, explanation, domain and rule-based URL-shape
  warning signs.
- The link is **never opened, visited or fetched** (`url_opened: false`).

### C. Screenshot Scanner (`/screenshot`)
- Upload a screenshot (PNG, JPG/JPEG or WEBP, max 5 MB) by drag-and-drop or file picker.
- Step 1: **Extract text (OCR)** with Tesseract OCR and/or EasyOCR, after OpenCV preprocessing.
- Step 2: Review and correct the extracted text, then **Scan extracted text** - the message model
  checks the text and the URL model checks every link found inside it (max 3 links).
- Shows OCR metadata: engine used, languages used, missing language data, confidence, image info
  and notes.

### D. QR Scanner (`/qr`)
- Upload a QR code image (PNG, JPG/JPEG or WEBP, max 5 MB).
- Decodes QR codes locally with OpenCV QRCodeDetector and/or pyzbar.
- Supports several QR codes in one image (up to 5 analysed).
- A link inside the QR code goes to the URL model, normal text goes to the message model.
- Unreadable images and images without a QR code are reported honestly ("Not analysed").
- Links inside QR codes are **never opened**.

### E. Dashboard (`/`)
- 8 statistic cards from real database rows: Total Scans, Likely Safe, Suspicious, Potential Scam,
  Message Scans, URL Scans, Screenshot Scans and QR Code Scans.
- 3 charts (Chart.js, bundled locally so it works offline):
  Detection Result Distribution, Scan Type Distribution and Daily Scanning Activity (last 7 days).
- Recent activity list, live refresh after every saved scan and every 15 seconds while the page is
  visible.

### F. Scan History (`/history`)
- View previous scans with pagination (10 per page).
- Search by scan ID, domain/label, scan type, result or model prediction.
- Filter by scan type and detection result.
- View full details of a scan (`/history/<id>`): final result, original model prediction,
  confidence, probabilities, rule-based indicators, explanation, recommended safety action, OCR/QR
  metadata.
- Delete one record, or clear all history - both with confirmation and CSRF protection.

### G. Security and privacy features
- Input validation for messages (max 5000 characters), URLs (max 2048 characters) and images
  (formats PNG/JPEG/WEBP, max 5 MB, max 25 million pixels).
- CSRF protection on all forms and API calls.
- Security headers: Content-Security-Policy, X-Content-Type-Options, X-Frame-Options,
  Referrer-Policy, Permissions-Policy.
- Session cookie is HttpOnly and SameSite=Lax.
- Parameterised SQL queries (SQL injection safe) and escaped HTML output.
- No personal data stored: messages are saved only as "Message (N characters, language)", URLs
  only as the domain, OCR text and QR content are never saved.
- Uploaded images are processed in memory only - never written to disk.
- No open redirects, no path traversal, no stack traces shown to users.

### H. Honesty guarantees
- Confidence shown is the model's own softmax probability for its predicted label.
- If a model cannot load, the page shows a clear error and a **Try again** button - there is no
  fake fallback result.
- If OCR or a QR decoder is missing, the app says exactly what is missing.
- Rule-based warning signs and recommended safety actions are clearly labelled as **not produced
  by the AI model**.

---

## 6. Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11+ (tested on Python 3.13.1) |
| Web framework | Flask 3 |
| Frontend | HTML5, CSS3, plain JavaScript (no framework) |
| Charts | Chart.js 4.4.7 (local file: `static/js/vendor/chart.umd.js`) |
| AI runtime | PyTorch (CPU), Hugging Face Transformers, SentencePiece |
| Message AI model | `Horizon-Labs/phishing-scam-detector-base` |
| URL AI model | `songhieng/TinyBERT-URL-Detection-1.0` |
| OCR | Tesseract OCR (via `pytesseract`), EasyOCR |
| Image processing | OpenCV (`opencv-python-headless`), Pillow |
| QR decoding | OpenCV QRCodeDetector, pyzbar |
| Database | SQLite (built into Python) |
| Testing | pytest and unittest (`tests/` folder) |
| Platform | Windows 10/11 (also works on Linux/macOS) |

---

## 7. Project Architecture

A simple layered architecture (one Flask process, no external server needed):

```
Browser (HTML pages + CSS + JavaScript)
        |
        v
Flask app (app.py)
  - page routes  : / , /message , /url , /screenshot , /qr , /history , /history/<id> , /about
  - JSON APIs    : /api/scan/message , /api/scan/url , /api/ocr/extract ,
                   /api/scan/screenshot , /api/scan/qr , /api/stats ,
                   /api/models/status , /api/models/<key>/load , /api/ocr/status
  - security     : CSRF check, input validation, security headers, error handlers
        |
        +--> services/validators.py   (message, URL and image validation)
        +--> services/guidance.py     (fixed recommended safety action per verdict)
        +--> services/detectors.py    (simple keyword / URL-shape helpers only)
        |
        +--> message_detector.py --> model_loader.py --> Hugging Face message model
        +--> url_detector.py     --> model_loader.py --> Hugging Face URL model
        +--> image_processor.py  --> ocr_engine.py   --> Tesseract OCR / EasyOCR
        |                        --> qr_detector.py  --> OpenCV QRCodeDetector / pyzbar
        +--> content_analyzer.py (splits screenshot/QR content into text and links,
        |                         calls the right model for each, combines results)
        +--> database.py         --> SQLite (instance/scamshield.db)
```

Important design points:

- **AI models load once** in background threads (`model_loader.py`). The website is usable
  immediately while a model is still loading or downloading.
- **CPU inference is serialised** with a lock so two scans cannot fight over the CPU.
- **The browser never talks to any external site.** Chart.js is served locally and all processing
  happens on your computer.
- **Links are classified as text only.** Nothing in the app opens, visits or fetches a submitted or
  decoded URL.
- See **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** for a deeper explanation with diagrams.

---

## 8. AI Models Used

### Message model
- **Model ID:** `Horizon-Labs/phishing-scam-detector-base`
- **Type:** Hugging Face text classification model (loaded with `AutoTokenizer` and
  `AutoModelForSequenceClassification`, CPU only)
- **Labels reported by the model:** `fraud`, `spam`, `legitimate`
- **Mapping to website results:**

| Model label | Website result | Stored verdict |
|---|---|---|
| `fraud` | Potential Scam | `scam` |
| `spam` | Suspicious | `suspicious` |
| `legitimate` | Likely Safe | `safe` |

- **Confidence:** the softmax probability of the predicted label (shown as a percentage).
- The app checks the model's label names at load time and refuses to guess if they differ.

### URL model
- **Model ID:** `songhieng/TinyBERT-URL-Detection-1.0` (a fine-tuned TinyBERT model for URL
  detection - commonly referred to by its short name `TinyBERT-URL-Detection-1.0`)
- **Type:** Hugging Face text classification model (CPU only)
- **Labels reported by the model:** `phishing`, `legitimate`
- **Mapping to website results:**

| Model label | Website result | Stored verdict |
|---|---|---|
| `phishing` | Potential Scam | `scam` |
| `legitimate` | Likely Safe | `safe` |

### How confidence works (important)
- The confidence score is the **model's own probability** for the label it predicted
  (for example 0.93 = 93% confidence in its own output).
- It is **not** a scientifically calibrated probability that a message or link is really a scam in
  the real world. AI models can be wrong, especially on very short texts, new scam types, Hindi and
  mixed-language messages, or text the model has never seen.
- A low confidence (below 60%) adds a warning note to the explanation. The app never changes the
  model's predicted label.
- Long text is cut to the model's maximum token limit (capped at 512 tokens) and the result says so
  in a note.

### Where the models are stored
On first use the models are downloaded from Hugging Face into the `model_cache\` folder inside the
project. Later runs load from this local cache. You can test them with `check_models.bat`.

---

## 9. OCR Technologies

| Technology | Role |
|---|---|
| **Tesseract OCR** (`pytesseract`) | Primary OCR engine. Reads English (`eng`) and Hindi (`hin`) together as `eng+hin`, so mixed Hindi-English screenshots are read in one pass. |
| **EasyOCR** (`easyocr`) | Second OCR engine. Uses languages `en` and `hi`, runs on CPU. Models are downloaded once on first use. |
| **OpenCV** (`opencv-python-headless`) | Preprocesses the image before OCR: grayscale, dark-mode inversion, upscaling small images, denoising, contrast enhancement (CLAHE) and threshold fallback variants. Pillow is used as a fallback if OpenCV is missing. |

How the Screenshot Scanner works:
1. The uploaded image is checked (format, size, pixel count) and held in memory (not saved to
   disk).
2. `image_processor.py` prepares one or more versions of the image (e.g. grayscale, thresholded,
   upscaled for small screenshots).
3. `ocr_engine.py` runs the chosen engine (`auto` = Tesseract first, then EasyOCR if Tesseract
   cannot run or finds no readable text).
4. The extracted text is shown to the user for review. OCR can make mistakes, so the user can fix
   the text before scanning.
5. The reviewed text is analysed by the message model and every link inside it by the URL model.

OCR availability is reported honestly: an engine is shown as available only if it is really
installed and (for Tesseract) the needed language data exists. If no engine works, the API
returns HTTP 503 with the exact reason and nothing is saved.

---

## 10. QR Detection Technologies

| Technology | Role |
|---|---|
| **OpenCV QRCodeDetector** | Primary QR decoder (`detectAndDecodeMulti` / `detectAndDecode`). |
| **pyzbar** | Second QR decoder (needs the zbar library, which is bundled on Windows and needs the Microsoft Visual C++ Redistributable). |

How QR scanning works:
1. The uploaded image is validated and held in memory.
2. Several image variants are tried (original, grayscale, upscaled small images, sharpened and
   thresholded).
3. OpenCV is tried first, then pyzbar. Duplicate results are merged, and each decoded item records
   which decoder found it (`found_by`).
4. Up to 5 QR codes are analysed per image.
5. Each QR payload is classified:
   - a link (`http://`, `https://`, `www.`...) goes to the **URL model**;
   - any other text goes to the **message model**.
6. If a QR code contains both a link and text, both are analysed separately.
7. If no readable QR code is found, the result is "Not analysed" with a clear reason - no fake
   result is created.
8. Links inside QR codes are **never opened**.

---

## 11. Database Description

- **Engine:** SQLite (single file, no server needed).
- **File:** `instance/scamshield.db` (created automatically on first start).
- **Secret key file:** `instance/secret_key.txt` (generated once, used for Flask sessions; ignored
  by git).

### Table: `scans`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PRIMARY KEY AUTOINCREMENT | Scan ID |
| `scan_type` | TEXT (message / url / screenshot / qr) | Type of scan |
| `input_text` | TEXT | Short, privacy-safe label (never the message text or OCR text) |
| `verdict` | TEXT (safe / suspicious / scam / not_analyzed) | Final result |
| `summary` | TEXT | Short result label shown in history |
| `details_json` | TEXT (JSON) | Minimal non-personal details: probabilities, explanation, rule-based indicators, recommended action, OCR/QR metadata, domains |
| `is_demo` | INTEGER (0 or 1) | 1 = old demo row, 0 = real scan |
| `created_at` | TEXT (ISO 8601 UTC) | Date and time of the scan |
| `confidence` | REAL | Model confidence for the predicted label |
| `model_prediction` | TEXT | Original model label (e.g. `fraud`, `phishing`) |
| `model_id` | TEXT | Hugging Face model ID used |

**Indexes:** `idx_scans_created (created_at DESC)`, `idx_scans_type (scan_type)`,
`idx_scans_verdict (verdict)`.

### What is stored (privacy)
- **Message scans:** `Message (26 characters, English)` - the message text itself is **never**
  stored.
- **URL scans:** only the domain (e.g. `example.com`) - path and query are **never** stored.
- **Screenshot scans:** `Screenshot OCR text (132 characters, English)` - the OCR text is **never**
  stored; only OCR metadata (engine, languages, confidence) is kept.
- **QR scans:** a link keeps only the domain (`QR link: example.com`), text keeps only its length
  (`QR text (48 characters)`).
- **Uploaded images are never saved.**

Old Phase 1 databases are upgraded automatically (missing columns are added on start).

---

## 12. Project Folder Structure

```
ScamShield_AI/
├── app.py                    Flask app: page routes, JSON APIs, security, error handlers
├── config.py                 Settings (limits, model IDs, OCR/QR options, cookie flags)
├── database.py               SQLite helpers (schema, stats, history, delete, clear)
├── init_db.py                Creates / upgrades the database
├── model_loader.py           Load-once background model loading + Classifier wrapper
├── message_detector.py       Message model -> website result
├── url_detector.py           URL model -> website result (never opens the link)
├── image_processor.py        Image loading + OpenCV preprocessing + QR variants
├── ocr_engine.py             Tesseract OCR + EasyOCR with honest availability
├── qr_detector.py            OpenCV QRCodeDetector + pyzbar
├── content_analyzer.py       Splits text/links, calls the right model, combines results
├── check_models.py           Downloads/tests the real AI models
├── check_engines.py          Tests Tesseract / EasyOCR / OpenCV / pyzbar on sample images
├── services/
│   ├── __init__.py
│   ├── validators.py         Message, URL and image validation
│   ├── detectors.py          Simple keyword / URL-shape helpers (not AI)
│   └── guidance.py           Fixed recommended safety actions (not from the model)
├── templates/                HTML pages (dashboard, message, url, screenshot, qr,
│   │                         history, scan_detail, about, error, base) + partials/_macros.html
├── static/
│   ├── css/style.css         Navy blue / white / green theme, responsive styles
│   ├── js/main.js            Drag & drop, preview, OCR review, result cards, charts, confirms
│   ├── js/vendor/chart.umd.js  Chart.js 4.4.7 (local copy, works offline)
│   └── img/logo.svg
├── tests/
│   ├── test_app.py           Phase 1+2 tests
│   ├── test_phase3.py        Phase 3 tests (content analysis, OCR, QR, UI markup)
│   ├── test_phase4.py        Phase 4 tests (dashboard, history, details, delete)
│   ├── test_phase5.py        Phase 5 tests (security, validation, DB, workflows)
│   ├── test_live_models.py   Live tests with the real AI models (opt-in)
│   ├── test_live_phase3.py   Live tests with real models + EasyOCR (opt-in)
│   ├── samples.py            Sample texts (English, Hindi, mixed)
│   ├── assets/               Safe sample screenshots and QR images
│   └── make_sample_images.py / .ps1   Optional sample generators
├── docs/
│   ├── ARCHITECTURE.md       Detailed architecture documentation
│   ├── TESTING_GUIDE.md      Full testing guide and manual checklist
│   ├── TESSERACT_SETUP.md    Tesseract OCR installation (incl. Hindi data)
│   ├── EASYOCR_SETUP.md      EasyOCR setup
│   └── QR_SETUP.md           OpenCV / pyzbar setup
├── instance/                 SQLite database + generated secret key (ignored by git)
├── model_cache/              Downloaded AI models (ignored by git, created on first run)
├── pytest.ini                pytest configuration
├── .env.example              Example optional settings (copy to .env if needed)
├── .gitignore
├── requirements.txt
├── setup.bat                 Creates venv, installs packages, creates database
├── run.bat                   Starts the app at http://127.0.0.1:5000
├── check_models.bat          Runs check_models.py inside the venv
├── check_engines.bat         Runs check_engines.py inside the venv
└── README.md                 This file
```

---

## 13. Software Requirements

- **Operating system:** Windows 10 or Windows 11 (64-bit). Linux and macOS also work.
- **Python:** 3.11 or newer (the project was tested on Python 3.13.1). Tick **"Add Python to PATH"**
  during installation.
- **Internet:** needed once to install packages and download the AI models.
- **Disk space:** about 3-4 GB free (PyTorch, EasyOCR and the AI models are large).
- **RAM:** 4 GB minimum, **8 GB recommended** if you use EasyOCR.
- **GPU:** not needed. Everything runs on the CPU.
- **Tesseract OCR for Windows** (separate installer) - recommended for the Screenshot Scanner.
- **Microsoft Visual C++ Redistributable** (usually already installed) - needed by pyzbar on
  Windows.
- A modern web browser (Chrome, Edge, Firefox).

---

## 14. Python Installation

1. Go to <https://www.python.org/downloads/> and download Python 3.11 or newer (64-bit).
2. Run the installer.
3. **Important:** tick **"Add python.exe to PATH"** at the bottom of the first installer screen.
4. Click **Install Now** and wait for it to finish.
5. Open Command Prompt (press `Win + R`, type `cmd`, press Enter) and check:

```bat
python --version
```

You should see something like `Python 3.13.1`. If you see an error, reinstall Python and make sure
"Add python.exe to PATH" is ticked.

---

## 15. Virtual Environment Setup

A virtual environment (`venv`) is a private folder for this project's packages, so they do not mix
with other projects.

Open Command Prompt **inside the `ScamShield_AI` project folder** and run:

```bat
python -m venv venv
venv\Scripts\activate
```

After activation you will see `(venv)` at the start of the command line.

- To leave the environment later, type `deactivate`.
- Every time you open a new Command Prompt, run `venv\Scripts\activate` again before using Python
  commands for this project.
- `setup.bat` does this step for you automatically.

---

## 16. Dependency Installation

### Easy way (Windows)
Double-click **`setup.bat`** in the project folder. It creates `venv`, installs all packages from
`requirements.txt` and creates the database. Wait until it says **Setup complete**.

### Manual way
With the virtual environment active, in the project folder:

```bat
pip install -r requirements.txt
python init_db.py
```

### What gets installed (`requirements.txt`)

| Package | Purpose |
|---|---|
| `Flask` | Web framework |
| `Pillow` | Opening and checking images |
| `transformers`, `torch`, `sentencepiece` | Running the Hugging Face AI models on CPU |
| `pytesseract` | Python interface to Tesseract OCR |
| `opencv-python-headless` | Image preprocessing and QR decoding |
| `pyzbar` | Second QR decoder |
| `easyocr` | Second OCR engine |
| `qrcode[pil]` | Only used by the optional sample image generator |
| `pytest` | Running the automated tests |

PyTorch and EasyOCR are large, so installation can take several minutes. You need internet for
this step.

---

## 17. Hugging Face Model Setup

The two models are downloaded automatically the first time the app (or the check script) needs
them.

### Recommended: run the check script once
Double-click **`check_models.bat`** (or run `python check_models.py` with the venv active). It:

1. Downloads both models into the `model_cache\` folder **once**.
2. Loads them on the CPU.
3. Prints the real predictions and probabilities for harmless sample texts.
4. Reports a clear error if something fails.

### Model details
- Message model: `Horizon-Labs/phishing-scam-detector-base` (labels `fraud`, `spam`, `legitimate`).
- URL model: `songhieng/TinyBERT-URL-Detection-1.0` (labels `phishing`, `legitimate`).

### Where the models are saved
- Default folder: `ScamShield_AI\model_cache\` (ignored by git; do not commit or share this
  folder).
- You can change the folder with the environment variable `SCAMSHIELD_MODEL_CACHE` (or in a `.env`
  file - see `.env.example`).

### Offline use after the first download
After the models have been downloaded once, you can work without internet. To force offline mode:

```bat
set HF_HUB_OFFLINE=1
set TRANSFORMERS_OFFLINE=1
python app.py
```

### If a model cannot be loaded
The page shows the model state and a **Try again** button. The app never shows a fake result. The
other model and all other features keep working.

---

## 18. Tesseract Installation

Tesseract OCR is a free program that reads text from images. It is the primary OCR engine for the
Screenshot Scanner.

1. Download the **UB Mannheim Windows installer** for Tesseract OCR (search "Tesseract OCR UB
   Mannheim Windows installer" or use the link in `docs\TESSERACT_SETUP.md`).
2. Run the installer.
3. On the component screen, open **Additional language data (download)** and select **Hindi** (keep
   **English** selected).
4. Keep the default install folder `C:\Program Files\Tesseract-OCR\` and finish the installation.
5. Check it in a **new** Command Prompt:

```bat
"C:\Program Files\Tesseract-OCR\tesseract.exe" --version
"C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
```

The language list should include `eng` and `hin`.

6. If you installed Tesseract in a different folder, set the path (or put it in a `.env` file):

```bat
set SCAMSHIELD_TESSERACT_CMD=D:\Tools\Tesseract-OCR\tesseract.exe
```

The app tries to find Tesseract automatically in `PATH` and the usual Windows folders. Full steps
and troubleshooting: **[`docs/TESSERACT_SETUP.md`](docs/TESSERACT_SETUP.md)**.

---

## 19. Hindi and English OCR Configuration

ScamShield AI supports **English (`eng`)**, **Hindi (`hin`)** and **mixed Hindi-English** text.

### Tesseract (primary)
- The app always requests both languages together: `eng+hin`. This lets Tesseract read mixed
  screenshots in a single pass.
- Tesseract needs two language files in its `tessdata` folder:
  - `eng.traineddata` (English)
  - `hin.traineddata` (Hindi)
- These are installed by ticking **Hindi** in the installer (Section 18). If Hindi was not ticked,
  you can copy `hin.traineddata` from the official `tessdata_best` / `tessdata` repository into
  `C:\Program Files\Tesseract-OCR\tessdata\` (details in `docs/TESSERACT_SETUP.md` section 2).
- If the language data is stored in another folder, set:

```bat
set SCAMSHIELD_TESSDATA_PREFIX=C:\Program Files\Tesseract-OCR\tessdata
```

- If `hin.traineddata` is missing, the app **still reads English** but clearly warns that Hindi
  data is missing. It does not hide the problem.

### EasyOCR (second engine)
- Uses the language codes `en` and `hi` together.
- If the Hindi model cannot be loaded, EasyOCR can fall back to English only and says so in the
  OCR notes.

### How to verify Hindi + English OCR
1. Start the app and open **Screenshot Scanner** (`/screenshot`).
2. The status banner should show Tesseract with installed languages including `eng` and `hin`.
3. Upload `tests\assets\screenshot_hi.png` (Hindi) or `screenshot_mixed.png` (mixed) and click
   **Extract text (OCR)**.
4. The OCR details should show **Languages used: eng, hin**. Mixed screenshots should show both
   Devanagari and English text.
5. You can also open `http://127.0.0.1:5000/api/ocr/status` in the browser to see the exact status.

> Note: Hindi and mixed-language **classification** quality depends on how well the AI message
> model was trained on Hindi. The app adds a note about this whenever it analyses a non-English
> message.

---

## 20. EasyOCR Setup

EasyOCR is the second OCR engine. It is already listed in `requirements.txt`, so `setup.bat` /
`pip install -r requirements.txt` installs it.

- **CPU only:** the app uses EasyOCR with `gpu=False`.
- **Languages:** `en` (English) and `hi` (Hindi).
- **Models:** downloaded automatically on the **first OCR run** with EasyOCR (internet needed
  once). They are stored in `model_cache\easyocr\` (ignored by git).
- **First run is slow:** model download and first load can take a few minutes. The page shows
  "EasyOCR is starting..." while this happens.
- **Optional folder override:** `SCAMSHIELD_EASYOCR_MODELS` (or put it in a `.env` file).
- **If EasyOCR is not installed or fails:** the app still works with Tesseract. If you choose
  EasyOCR explicitly and it cannot run, you get a clear error (HTTP 503) and nothing is saved.

Full guide: **[`docs/EASYOCR_SETUP.md`](docs/EASYOCR_SETUP.md)**.

---

## 21. pyzbar Setup for Windows

pyzbar is the second QR decoder. OpenCV QRCodeDetector is tried first, then pyzbar.

1. `pyzbar` is installed by `requirements.txt` (through `setup.bat`).
2. On Windows, pyzbar needs the **Microsoft Visual C++ Redistributable for Visual Studio
   2015-2022 (x64)**. It is already installed on most PCs; if not, download and install it from
   the Microsoft website.
3. Test it with **`check_engines.bat`** (or `python check_engines.py`). It prints the status of
   OpenCV QRCodeDetector and pyzbar, then decodes the safe QR sample images in `tests\assets`.

If pyzbar cannot load, the QR Scanner still works with OpenCV QRCodeDetector. If neither works,
the page clearly says that no QR decoder is available (HTTP 503) - no fake result is shown.

Full guide: **[`docs/QR_SETUP.md`](docs/QR_SETUP.md)**.

---

## 22. Application Execution

### Recommended (Windows)
1. Double-click **`run.bat`**.
2. Your browser opens **http://127.0.0.1:5000** automatically.
3. The first start downloads/loads the AI models in the background; the website is usable
   immediately and shows model status on each scanner page.

### Manual
```bat
venv\Scripts\activate
python app.py
```

Then open <http://127.0.0.1:5000> in your browser. Press `Ctrl + C` in the terminal to stop the
app.

### Optional checks before a demo
```bat
check_models.bat     :: downloads/tests the two AI models
check_engines.bat    :: tests Tesseract / EasyOCR / OpenCV / pyzbar on sample images
```

### Pages
| Page | Address |
|---|---|
| Dashboard | `/` |
| Message Scanner | `/message` |
| URL Scanner | `/url` |
| Screenshot Scanner | `/screenshot` |
| QR Scanner | `/qr` |
| Scan History | `/history` |
| Scan Detail | `/history/<id>` |
| About Project | `/about` |

### Optional settings
Copy `.env.example` to `.env` in the project folder and uncomment only what you need (for example
`SCAMSHIELD_OCR_ENGINE`, `SCAMSHIELD_MODEL_CACHE`, `SCAMSHIELD_TESSERACT_CMD`). Real environment
variables always take priority. Never commit your `.env` file.

---

## 23. Testing Instructions

### Automated tests (fast, offline)
From the project folder with the virtual environment active:

```bat
venv\Scripts\activate
python -m pytest
```

or, without pytest:

```bat
python -m unittest discover -s tests -v
```

What the automated suite covers:

| Test file | What it checks |
|---|---|
| `tests/test_app.py` | Pages, CSRF, validation, message/URL label mapping, confidence pass-through, model-unavailable behaviour, minimal storage, HTML escaping |
| `tests/test_phase3.py` | Content analysis, OCR/QR APIs, engine selection logic, image preprocessing, real QR decoding and real Tesseract OCR on sample images, UI markup |
| `tests/test_phase4.py` | Dashboard cards and charts from real rows, history search/filters/pagination, detail pages, delete/clear with CSRF and safe redirects, safety actions, duplicate protection |
| `tests/test_phase5.py` | Security headers, cookie flags, no inline scripts, error responses without internals, upload limits (size, pixels, decompression bomb), path traversal, invalid inputs, unknown OCR engine, no-network safety, SQL injection attempts, DB indexes/timeout, tokenizer logic, all four workflows end to end |

**Mocked vs real:**
- The automated tests are **offline**. AI model inference is replaced by a `FakeClassifier` test
  double (inside `tests/` only - the app itself never uses it). OCR and QR decoding are mocked in
  tests that only check their output shape.
- Real-engine tests in `test_phase3.py` (OpenCV/pyzbar QR decoding and Tesseract OCR) run when
  those tools are installed and are **skipped honestly** with a reason when they are not.
- Live tests with the **real Hugging Face models and real EasyOCR** are skipped unless you enable
  them:

```bat
set SCAMSHIELD_RUN_LIVE_TESTS=1
python -m pytest tests/test_live_models.py tests/test_live_phase3.py -v
```

(or `python -m unittest tests.test_live_models tests.test_live_phase3 -v`).

### Engine check with real sample images
```bat
check_engines.bat
```

### Manual testing
Follow **[`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md)** - it explains every safe sample image
in `tests\assets` (English, Hindi, mixed, QR with URL, QR with text, two QR codes, no QR code) and
gives a step-by-step checklist for all four scanners, the dashboard, history and responsive
layout.

---

## 24. Common Errors and Solutions

| Problem | Cause | Solution |
|---|---|---|
| `'python' is not recognized` | Python not added to PATH | Reinstall Python and tick "Add python.exe to PATH", or use `py -3.11` |
| `ModuleNotFoundError: No module named 'flask'` (or `torch`, `cv2`, `pytesseract`, `pyzbar`) | Wrong environment | Run `venv\Scripts\activate` first, or run `setup.bat` again |
| `Could not download or find the model` | No internet on first run, or wrong model ID | Check the internet connection and press **Try again**; or run `check_models.bat` |
| Model stays on "loading" for a long time | First download is large | Wait a few minutes; check the console window for progress |
| `transformers` / `torch` not installed message | Packages missing | Run `setup.bat` or `pip install -r requirements.txt` |
| Tesseract not found | Tesseract not installed or installed in a custom folder | Install Tesseract (Section 18) or set `SCAMSHIELD_TESSERACT_CMD`; press **Re-check** |
| Tesseract warning: missing Hindi data | `hin.traineddata` missing | Add Hindi language data (Section 19, `docs/TESSERACT_SETUP.md`) |
| EasyOCR says "starting" for a long time or fails | First run downloads models | Connect to the internet once; see `docs/EASYOCR_SETUP.md` |
| pyzbar fails to load | Visual C++ Redistributable missing | Install it (Section 21, `docs/QR_SETUP.md`); OpenCV still works |
| Upload rejected: "only PNG, JPG/JPEG or WEBP" | Unsupported file format | Use a PNG, JPG/JPEG or WEBP image |
| Upload rejected: "too large" | Image is over 5 MB | Compress or resize the image |
| Upload rejected: "dimensions are too large" | Very large image (over 25 million pixels) | Resize the image before uploading |
| Screenshot says "No readable text was found" | Blurry, dark or blank image | Use a clearer screenshot or type the text in the review box |
| QR says "No readable QR code found" | QR is cut off, blurry or missing white border | Upload a clear, complete QR image |
| `Address already in use` / port 5000 busy | Another program is using the port | Stop the other app, or change `port=5000` at the bottom of `app.py` |
| Page shows "Security token missing or expired" | Old tab after a restart | Refresh the page (F5) and try again |
| Hindi text looks garbled in the Command Prompt | Console encoding | Run `chcp 65001`, or read the text in the website review box |
| `git` shows `instance/`, `model_cache/` or `.env` | These are private files | Do not commit them - `.gitignore` already excludes them |

---

## 25. Project Limitations

1. **Confidence is not a guarantee.** The score is the model's own probability for its predicted
   label, not a calibrated real-world probability of fraud. AI predictions can be wrong. In live
   checks the URL model even flagged benign URLs such as `https://www.wikipedia.org/` as phishing,
   so always treat a single result as a warning signal, not proof.
2. **English focus of the AI models.** Hindi and mixed-language classification depends on how well
   the model was trained on that language; the app warns about this.
3. **OCR mistakes are possible.** Tesseract and EasyOCR can misread characters (especially small or
   blurry text and URLs). This is why the Screenshot Scanner always shows the text for review
   first.
4. **Hindi OCR needs extra data.** Tesseract needs `hin.traineddata`; EasyOCR needs its Hindi model
   downloaded once.
5. **Limits:** messages up to 5000 characters, URLs up to 2048 characters, images up to 5 MB and
   25 million pixels, max 5 QR codes per image, max 3 links checked in one screenshot.
6. **Long text is truncated** to the model's token limit (max 512 tokens); the result shows a note.
7. **No live URL checking.** The URL scanner classifies the URL text only. It does not visit the
   website, check certificates or query blacklists - by design, for safety.
8. **Single-user local tool.** No user accounts or login; it is designed to run on
   `127.0.0.1` (your own computer). The SQLite database is a single local file.
9. **CPU only.** Inference is serialised on the CPU; it is fast enough for individual scans but not
   designed for high traffic.
10. **First run needs internet** to download packages, the two AI models and EasyOCR's models.
11. **Results are advice, not proof.** Always verify with the organisation through its official app,
    website or phone number. Never share OTPs, PINs or passwords.

---

## 26. Future Scope

1. **More languages:** add regional Indian languages (Marathi, Tamil, Telugu, Bengali, Gujarati)
   and language detection before choosing the model.
2. **Multilingual fine-tuned models:** train or fine-tune a model on real Hinglish/Hindi scam
   datasets for better mixed-language accuracy.
3. **Screenshot-image scam detection:** add an image classifier to detect fake payment screenshots
   and edited images.
4. **Browser extension:** right-click a link or selected text to scan it with the same API.
5. **Mobile app / PWA:** installable mobile interface with share-to-scan support for WhatsApp and
   SMS.
6. **Report export:** export scan history as PDF or CSV for records or presentations.
7. **User accounts and cloud deployment:** optional login, per-user history and deployment on a
   server with HTTPS.
8. **Email / WhatsApp bot integration:** forward suspicious messages to a bot that replies with the
   result.
9. **Optional reputation lookups:** domain age, WHOIS or public blocklist checks (only when the
   user explicitly asks; still without opening the link).
10. **Explainable AI:** highlight which words or URL parts influenced the model's decision.
11. **Admin dashboard:** model status, scan volume and error monitoring for an organisation.
12. **Continuous improvement:** collect corrected labels (with user consent) to improve the models
    over time.

---

*ScamShield AI results are warning signals, not guarantees. Never share OTPs, PINs, passwords or
bank details. Always verify with the organisation through its official app, website or phone
number.*

*More documentation: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) &middot;
[`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md) &middot;
[`docs/TESSERACT_SETUP.md`](docs/TESSERACT_SETUP.md) &middot;
[`docs/EASYOCR_SETUP.md`](docs/EASYOCR_SETUP.md) &middot;
[`docs/QR_SETUP.md`](docs/QR_SETUP.md)*
