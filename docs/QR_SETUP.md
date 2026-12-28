# QR Code Setup Guide (OpenCV + pyzbar)

ScamShield AI decodes QR codes **locally** on your own computer with two decoders:

| Decoder | Package | Notes |
|---|---|---|
| A. OpenCV QRCodeDetector | `opencv-python-headless` | Installed by `requirements.txt` / `setup.bat`. Supports several QR codes in one image (`detectAndDecodeMulti`). |
| B. pyzbar (zbar) | `pyzbar` | Second decoder; often reads blurry/small QR codes that OpenCV misses. Needs the zbar native library (on Windows: bundled with the wheel + Microsoft Visual C++ Redistributable). |

Both decoders are used together when available: OpenCV first, then pyzbar. A payload found by
both is only listed once, with `found_by: ["opencv", "pyzbar"]`. You can also use only one of
them - the app works as long as at least one decoder is available.

> QR content is only returned as **text**. ScamShield AI **never opens, visits or fetches** a
> link found in a QR code. A link goes to the existing URL model, normal text goes to the message
> model, and when both are present they are analysed separately.

---

## 1. Install the Python packages (inside the virtual environment)

Both packages are in `requirements.txt`:

```
opencv-python-headless>=4.8
pyzbar>=0.1.9
```

Run `setup.bat`, or manually:

```bat
venv\Scripts\activate
pip install -r requirements.txt
```

`opencv-python-headless` is the version without GUI windows - it is the right choice for a Flask
web app and has no extra system dependencies on Windows.

---

## 2. pyzbar and the zbar dependency

### Windows (recommended setup)
1. `pip install pyzbar` installs the Python wrapper **and** the zbar DLLs (`libzbar-64.dll`)
   for 64-bit Python.
2. pyzbar still needs the **Microsoft Visual C++ Redistributable** (the zbar DLL is built against
   it). If it is not already on your PC, install the 64-bit (x64) runtime from Microsoft:
   - Visual Studio 2013 x64 redistributable:
     <https://www.microsoft.com/en-us/download/details.aspx?id=40784> (`vcredist_x64.exe`)
   - And/or the latest Visual C++ 2015-2022 x64 redistributable:
     <https://aka.ms/vs/17/release/vc_redist.x64.exe>
3. Restart ScamShield AI (or press **Re-check** on the QR Scanner page).

Without the redistributable, `from pyzbar import pyzbar` fails with a DLL load error. The app
catches this and shows:
*"pyzbar is installed but could not be loaded (...). On Windows install the Microsoft Visual C++
Redistributable; see docs/QR_SETUP.md."* OpenCV QRCodeDetector keeps working meanwhile.

### Linux
```bash
sudo apt install libzbar0          # Debian / Ubuntu
# or: sudo dnf install zbar
pip install pyzbar
```

### macOS
```bash
brew install zbar
pip install pyzbar
```

---

## 3. Verify the setup

Quick Python check (inside the venv):

```bat
python -c "import cv2; print('OpenCV QRCodeDetector:', hasattr(cv2, 'QRCodeDetector'))"
python -c "from pyzbar import pyzbar; print('pyzbar OK')"
```

Full check with the safe sample images in `tests\assets`:

```bat
check_engines.bat
```

Expected output:
```
QR summary  : QR decoding is available with: opencv and pyzbar.
...
QR CODE DETECTION (real decoding on sample images)
- QR code with a link (qr_url.png)          found=1
- QR code with normal text (qr_text.png)    found=1
- Two QR codes in one image (qr_multi.png)  found=2
- Image without any QR code (no_qr.png)     found=0   (with a "No readable QR code was found" note)
```

On the website, open <http://127.0.0.1:5000/qr>. The engine status banner lists
**OpenCV QRCodeDetector** and **pyzbar** with their availability, and a **Re-check** button.

If no decoder is available at all, the QR Scanner page says so and the API returns HTTP 503 with
`qr_status` - it never pretends a QR code was read.

---

## 4. How detection works (`qr_detector.py`)

1. Check decoder availability (`qr_status()`); raise `QrUnavailable` if neither decoder works.
2. Prepare image variants with OpenCV (`image_processor.prepare_qr_variants`):
   - `original` (colour, upright, EXIF rotation applied, transparency flattened on white)
   - `grayscale`
   - `upscaled_2.00x` (only for small images, smaller side under 600 px)
   - `sharpened_otsu` (sharpened + Otsu threshold, helps with compressed screenshots)
3. For each available decoder (OpenCV, then pyzbar) and each variant:
   - OpenCV: `detectAndDecodeMulti` (finds several QR codes in one image), falling back to
     `detectAndDecode`.
   - pyzbar: `pyzbar.decode(image, symbols=[ZBarSymbol.QRCODE])` (also tries a grayscale copy).
4. Remove duplicate payloads (the same QR found by both decoders is listed once with all decoders
   in `found_by`), strip NUL characters and whitespace.
5. If more than `MAX_QR_CODES` (default **5**, `config.py`) QR codes are found, only the first 5
   are analysed and a note says so.
6. If nothing is found, the result is `not_analyzed` with the label *"No readable QR code found"*
   and a helpful reason (complete, sharp, quiet white border). No model is called and nothing is
   invented.
7. Each payload is classified automatically:
   - whole payload is a link (`http://`, `https://`, `www.`) -> **URL model** (`url_detector`)
   - otherwise -> **message model** (`message_detector`)
   - several QR codes -> one analysis per payload; the overall result is the most serious one.

Result extras returned by `POST /api/scan/qr`:
- `qr`: `{found, count, backends_available, backends_used, notes}`
- `qr_items`: `[{content, kind: "url"|"text", found_by: [...]}]`
- `analyses`: one entry per QR code (type, verdict, model prediction, confidence, probabilities,
  indicators, domain, `url_opened: false`, ...)
- `image`: `{format, width, height}`
- `notice`, `extracted_text`, `primary_index`

---

## 5. Troubleshooting

| Problem | Solution |
|---|---|
| Banner: *"No QR decoder is available"* | Run `setup.bat` (or `pip install opencv-python-headless pyzbar`) in the project venv, then press **Re-check**. |
| *"pyzbar is installed but could not be loaded (...)"* | Install the Microsoft Visual C++ Redistributable (section 2) and restart the app. |
| `ImportError: Unable to find zbar shared library` (Linux/macOS) | Install `libzbar0` / `zbar` with your system package manager. |
| OpenCV missing | `pip install opencv-python-headless` (setup.bat does this). The status banner shows OpenCV as unavailable. |
| A QR code is not detected | Use a sharp, complete QR code screenshot with the white border (quiet zone) visible. Don't crop into the black modules, avoid heavy glare or extreme perspective. The detector already tries grayscale, upscaling (small images) and a sharpened+threshold variant. |
| Only one of two QR codes is found | The two QR codes must both be fully visible and well separated. More than 5 codes in one image are not analysed (a note explains this). |
| QR image contains a link - was it opened? | **No.** The link is only classified as text by the URL model. `url_opened` is always `false` and the result notice says "No link was opened or visited". |
| Image without QR code gives an error? | It gives a normal result with verdict *Not analysed* and label *"No readable QR code found"*; it is saved in history as "not analysed". |
| Invalid image file (GIF, text file, corrupt file, over 5 MB) | Rejected with HTTP 400 and a clear message (PNG, JPG/JPEG or WEBP only, max 5 MB). |
| Privacy | The uploaded image is not saved. QR links keep only the domain in history; QR text keeps only its character count. |
