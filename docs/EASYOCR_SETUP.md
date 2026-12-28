# EasyOCR Setup Guide

ScamShield AI uses **EasyOCR** as the second OCR engine for the Screenshot Scanner. It reads
**English (`en`)**, **Hindi (`hi`)** and mixed Hindi-English screenshots directly with PyTorch,
without a separate program like Tesseract.

- In **Auto** mode the app tries Tesseract first and uses EasyOCR as the fallback (or when
  Tesseract finds no text).
- You can also select **EasyOCR** directly in the **OCR engine** dropdown on the Screenshot
  Scanner page.
- EasyOCR is optional. If it is not installed, Tesseract can do all the OCR work. If neither
  engine is usable, the page says so clearly instead of pretending OCR worked.

---

## 1. Installation

EasyOCR is already listed in `requirements.txt`:

```
easyocr>=1.7.1
```

Recommended: let `setup.bat` install everything (it creates the virtual environment and installs
all packages, including PyTorch CPU and EasyOCR):

```bat
setup.bat
```

Manual install (inside the virtual environment):

```bat
venv\Scripts\activate
pip install -r requirements.txt
```

Notes:
- EasyOCR installs **PyTorch** and **torchvision** (several hundred MB). The first installation
  needs internet.
- Use 64-bit Python 3.11 on Windows. 4 GB RAM is the minimum; **8 GB RAM recommended** because
  PyTorch and the OCR models run in memory.
- No GPU is needed: the app always creates the reader with `gpu=False` (CPU inference).

---

## 2. Models and language readers

The app creates the reader like this (`ocr_engine.py`):

```python
easyocr.Reader(["en", "hi"], gpu=False,
               model_storage_directory="model_cache/easyocr",
               download_enabled=True, verbose=False)
```

- `en` = English, `hi` = Hindi. Both are requested together, which is what lets EasyOCR read
  English, Hindi and mixed Hindi-English screenshots.
- **Models are downloaded automatically on the first OCR run with EasyOCR.** Internet is needed
  for that first run only. The download is stored in the `model_cache\easyocr` folder inside the
  project (about 300 MB for the detection model + English/Hindi recognition models; the detection
  model file is `craft_mlt_25k.pth` and the Hindi model is `devanagari.pth`).
- The very first reader start can take **30-90 seconds** (download + model loading). The status
  banner shows that EasyOCR is starting, and the Screenshot Scanner shows the OCR processing
  indicator. Later runs load from the cache much faster (still a few seconds to initialise).
- The `model_cache` folder is **not** part of the project repository (it is ignored by git) and is
  safe to delete: the next EasyOCR run downloads the models again.
- Want the models in another folder? Set `SCAMSHIELD_EASYOCR_MODELS` (default:
  `<project>\model_cache\easyocr`).

After a successful start, the status is `ready` and the page banner shows
*"EasyOCR is ready (languages: English, Hindi)."*

---

## 3. What happens when something goes wrong (honest error handling)

EasyOCR state values in `/api/ocr/status` -> `ocr.easyocr.state`:

| State | Meaning |
|---|---|
| `not_installed` | The `easyocr` package is not installed. |
| `not_started` | Installed, but the reader has not been created yet. `ready` is `false` - the app does not claim it works until it has really started. |
| `loading` | The reader is starting / models are downloading. |
| `ready` | The reader is initialised. `ready` is `true` and the loaded languages are listed. |
| `error` | Initialisation failed; `message` explains why. |

Error handling built into the app:
- **Download / network problems** (no internet, proxy, SSL, timeouts, failed download): the error
  message says that EasyOCR could not download or load its models and that internet is needed for
  the first run. The HTTP API returns a clear error (503) and the page shows it.
- **Hindi model fails but English loads**: the app falls back to an English-only reader and
  reports it honestly in the OCR metadata ("EasyOCR could not load the model for: hi (Hindi)").
- If EasyOCR was forced and it cannot start, the page shows the error and **does not** silently
  switch to another engine or invent text.
- In Auto mode, if Tesseract fails and EasyOCR also fails, the error lists both reasons.

---

## 4. Verify EasyOCR

1. Start the app (`run.bat`) and open <http://127.0.0.1:5000/screenshot>. The engine status
   banner shows the EasyOCR line (installed / ready / state). Use **Re-check** after installing
   something new.
2. Or run the engine check script from the project folder:
   ```bat
   check_engines.bat
   ```
   It tries both OCR engines on the sample screenshots in `tests\assets`:
   - English (`screenshot_en.png`)
   - Hindi (`screenshot_hi.png`)
   - Mixed Hindi-English (`screenshot_mixed.png`)

   For EasyOCR, the first run downloads the models, so allow a few minutes. The script prints
   the extracted text, engine used, languages used and OCR confidence. EasyOCR may read URLs less
   accurately than Tesseract (e.g. `http://` can become `http  / /`); that is reported as a
   warning and is exactly why the app lets you review the text before scanning.
3. Or call the API directly (needs the CSRF token, which the website sends automatically):
   ```
   POST /api/ocr/extract      form-data: image=<file>, engine=easyocr
   ```

---

## 5. EasyOCR vs Tesseract in ScamShield AI

| | Tesseract OCR | EasyOCR |
|---|---|---|
| Installation | Separate Windows installer + language files (`docs/TESSERACT_SETUP.md`) | `pip install easyocr` (done by `setup.bat`) |
| Models | `eng.traineddata`, `hin.traineddata` in `tessdata` | Downloaded automatically on first run into `model_cache\easyocr` |
| Speed on CPU | Fast (about 1-3 s per screenshot) | Slower (first run 30-90 s; later runs several seconds) |
| English | Very good on clean screenshots | Good |
| Hindi / mixed | Good with `hin` installed | Good, but Devanagari punctuation may differ |
| Confidence shown | Mean word confidence from Tesseract | Mean detection confidence from EasyOCR |

Both engines receive the same OpenCV-preprocessed image variants from `image_processor.py`
(grayscale, dark-mode inversion, upscaling for small images, denoising, CLAHE contrast) and the
result always includes `engine_used`, `languages_used`, `languages_missing`, `preprocessing`,
`variant_used`, `ocr_confidence` and `notes`.

---

## 6. Troubleshooting

| Problem | Solution |
|---|---|
| *"The 'easyocr' package is not installed."* | Run `setup.bat` again, or `pip install easyocr`. |
| *"EasyOCR could not download or load its models."* | Connect to the internet (a normal connection, not blocked by a proxy/firewall) and press **Try again** / run again. The first run must download the models. |
| EasyOCR keeps failing after a torch/torchvision error | Reinstall compatible versions inside the venv: `pip install --force-reinstall torch torchvision` then restart the app. |
| Very slow first use | Normal: model download + loading + CPU inference. Later runs use `model_cache\easyocr`. |
| Out of memory | Close other heavy programs; use the Tesseract engine instead (dropdown on the Screenshot Scanner page), which uses much less memory. |
| Not enough disk space | EasyOCR + PyTorch needs roughly 1.5-2 GB (packages + models). Delete `model_cache\easyocr` to reclaim the model files (they download again when needed). |
| Hindi text differs slightly (e.g. `।` read as `|`) | Normal OCR behaviour. Correct the text in the review box before clicking **Scan extracted text**. |
| `download_enabled` blocked in an offline lab | EasyOCR needs internet once. On an offline PC either copy a prepared `model_cache\easyocr` folder into the project, or use Tesseract with local `traineddata` files. |
