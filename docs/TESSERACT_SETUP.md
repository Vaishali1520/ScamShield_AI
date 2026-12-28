# Tesseract OCR Setup Guide (Windows)

ScamShield AI uses **Tesseract OCR** (through the `pytesseract` package) to read text from
screenshots in **English (`eng`)**, **Hindi (`hin`)** and **mixed Hindi-English** images.

> The Python package `pytesseract` is only a bridge. The real Tesseract program and its
> language files (`*.traineddata`) must be installed separately, as described below.
> ScamShield AI never pretends OCR works when Tesseract or its language data is missing:
> the Screenshot Scanner page and `/api/ocr/status` tell you exactly what is missing.

---

## 1. Install Tesseract OCR on Windows

1. Download the Windows installer from the **UB Mannheim** builds (the usual, up-to-date Windows
   installer for Tesseract 5):
   - <https://github.com/UB-Mannheim/tesseract/wiki>
   - Direct download page: <https://digi.bib.uni-mannheim.de/tesseract/> (choose the newest
     `tesseract-ocr-w64-setup-5.x.x...exe`, 64-bit).
2. Run the installer. Recommended options:
   - **Install for**: anyone who uses this computer (or just you).
   - **Components**: keep the default **Tesseract OCR** (the `tesseract.exe` program).
   - **Additional language data (download)**: tick **Hindi** (and keep **English**; English is
     always included by default).
   - Keep the default destination folder: `C:\Program Files\Tesseract-OCR\`.
3. Finish the installer. You should have:
   ```
   C:\Program Files\Tesseract-OCR\tesseract.exe
   C:\Program Files\Tesseract-OCR\tessdata\eng.traineddata
   C:\Program Files\Tesseract-OCR\tessdata\hin.traineddata
   ```
4. Check the installation (open a new **Command Prompt**):
   ```bat
   "C:\Program Files\Tesseract-OCR\tesseract.exe" --version
   "C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
   ```
   `--list-langs` should print at least:
   ```
   eng
   hin
   osd
   ```
   If `hin` is missing, see section 2.

You do **not** need to add Tesseract to the Windows `PATH`. ScamShield AI automatically looks in
the usual Windows install folders (see section 4).

---

## 2. Hindi language data setup

The app asks Tesseract to read with `lang="eng+hin"`, so **both** `eng.traineddata` and
`hin.traineddata` should exist in the `tessdata` folder.

### Option A - Re-run the installer and tick Hindi (easiest)
Run the Tesseract installer again (or choose **Modify** in *Apps & features*), select
**Additional language data (download)** and tick **Hindi**, then finish.

### Option B - Copy `hin.traineddata` manually
1. Download the Hindi model from the official `tessdata_best` (highest accuracy) or `tessdata`
   (faster, smaller) repository:
   - <https://github.com/tesseract-ocr/tessdata_best/raw/main/hin.traineddata> (~12 MB)
   - or <https://github.com/tesseract-ocr/tessdata/raw/main/hin.traineddata>
2. Copy the file into `C:\Program Files\Tesseract-OCR\tessdata\`.
   - Windows protects `Program Files`, so you may need administrator rights: open an
     **Administrator** File Explorer (or run `copy` from an Administrator Command Prompt), or
     right-click -> Copy, then paste into `tessdata` and choose **Continue**.
   - `eng.traineddata` is already there from the installer.
3. Check with `"C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs` -> `eng`, `hin`.

### Option C - Keep language data in your own folder (no admin rights needed)
If you cannot copy into `Program Files`, put the language files somewhere you can write, e.g.
`C:\Users\<your-name>\tessdata\`, containing `eng.traineddata`, `hin.traineddata` (and optionally
`osd.traineddata`), then set an environment variable before starting ScamShield AI:

```bat
set SCAMSHIELD_TESSDATA_PREFIX=C:\Users\<your-name>\tessdata
python app.py
```

The app also accepts the standard Tesseract variable `TESSDATA_PREFIX` if it is already set.

### What happens if Hindi data is missing?
The app is honest about it:
- The Screenshot Scanner status banner says *"Tesseract OCR is available ... Warning: missing
  Tesseract language data for Hindi."*
- OCR still runs with `eng` only, and the review box lists **Language data missing: hin (Hindi)**.
  Hindi text will probably not be extracted correctly.
- If no usable language data exists at all, OCR fails with a clear error message (HTTP 503)
  instead of returning invented text.

---

## 3. Configure ScamShield AI (optional environment variables)

| Variable | Purpose | Example |
|---|---|---|
| `SCAMSHIELD_TESSERACT_CMD` | Full path to `tesseract.exe` if it is installed in a non-standard folder | `D:\Apps\Tesseract-OCR\tesseract.exe` |
| `SCAMSHIELD_TESSDATA_PREFIX` | Folder that contains `eng.traineddata` / `hin.traineddata` (when not using the default `tessdata` folder) | `C:\Users\me\tessdata` |
| `SCAMSHIELD_OCR_ENGINE` | Default engine for the Screenshot Scanner: `auto` (Tesseract first, then EasyOCR), `tesseract` or `easyocr` | `tesseract` |

In the website you can always pick the OCR engine per screenshot from the **OCR engine**
dropdown (Auto / Tesseract OCR / EasyOCR).

---

## 4. Where ScamShield AI looks for Tesseract

`ocr_engine.py` searches in this order:
1. `SCAMSHIELD_TESSERACT_CMD` (or `TESSERACT_CMD`) environment variable, if set.
2. `tesseract.exe` on the Windows `PATH`.
3. `C:\Program Files\Tesseract-OCR\tesseract.exe`
4. `C:\Program Files (x86)\Tesseract-OCR\tesseract.exe`
5. `%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe` (per-user installs)
6. `%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe`

Language data (`*.traineddata`) is searched in: `TESSDATA_PREFIX` /
`SCAMSHIELD_TESSDATA_PREFIX`, `<tesseract.exe folder>\tessdata`, and the standard share folders
on Linux/macOS if you also run the project there.

---

## 5. Verify the setup

From the project folder (in the virtual environment created by `setup.bat`):

```bat
check_engines.bat
```
or
```bat
venv\Scripts\activate
python check_engines.py
```

Expected lines (version numbers may differ):
```
Tesseract : available=True  path=C:\Program Files\Tesseract-OCR\tesseract.exe
            languages=eng, hin, osd
```
and, under **OCR WITH TESSERACT**, the English, Hindi and mixed sample screenshots should print
the extracted text. You can also open <http://127.0.0.1:5000/screenshot> and read the engine
status banner at the top of the page.

If Tesseract is not installed yet, `check_engines.py` exits with a failure and explains what is
missing. It never reports a fake success.

---

## 6. How ScamShield AI runs Tesseract

- Language argument: `eng+hin` (only languages that are really installed are passed; missing ones
  are reported in the result notes and in the review panel).
- Tesseract options: `--oem 3 --psm 3` (LSTM engine, automatic page layout - best for screenshots
  with several lines of chat text).
- The image is prepared first by `image_processor.py` with OpenCV: grayscale, dark-mode inversion,
  upscaling of small screenshots, denoising, CLAHE contrast, plus adaptive-threshold and Otsu
  fallbacks. The extracted text is shown in the review box so the user can correct OCR mistakes
  **before** the message is classified.
- OCR confidence (0-1) is the mean of Tesseract's own word confidences. It is `null` when no
  words were found. It is shown as "OCR confidence", separate from the AI model's confidence.

---

## 7. Troubleshooting

| Problem | Solution |
|---|---|
| *"Tesseract OCR is not installed or was not found in the usual folders."* | Install it with the UB Mannheim installer, or set `SCAMSHIELD_TESSERACT_CMD` to the full path of `tesseract.exe`. Restart the app / `run.bat` after changing environment variables. |
| *"Tesseract was found ... but could not be started"* | The installation is incomplete or blocked. Reinstall Tesseract; check `tesseract.exe --version` in a new Command Prompt. |
| Banner warns *missing Tesseract language data for Hindi* | Add `hin.traineddata` (section 2). Check `tesseract --list-langs` shows `hin`. |
| *"language data it needs is missing"* | No `eng.traineddata` / `hin.traineddata` in the `tessdata` folder. Reinstall with English ticked, or use `SCAMSHIELD_TESSDATA_PREFIX`. |
| `Access is denied` when copying `hin.traineddata` | Copy as Administrator, or use Option C (`SCAMSHIELD_TESSDATA_PREFIX`). |
| *"The 'pytesseract' package is not installed."* | Run `setup.bat` or `pip install pytesseract`. |
| Hindi text reads as garbage | Make sure `hin` is listed as installed and shown in the review metadata ("Languages used: eng, hin"). Blurry or very small screenshots read worse - zoom/crop the screenshot or correct the text in the review box. |
| Tesseract is slow on a huge screenshot | Large images are not upscaled (only small ones are). Very tall screenshots take a few seconds; the page shows an OCR processing indicator while it runs. |
| Other OS (Linux/macOS) | Install `tesseract-ocr` and `tesseract-ocr-hin` with your package manager (e.g. `sudo apt install tesseract-ocr tesseract-ocr-hin`). The app searches the standard paths automatically. |

Remember: OCR can misread characters (for example `http://` or digits in a URL). That is why
ScamShield AI always shows the extracted text first and lets you correct it before scanning.
