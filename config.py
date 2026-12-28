"""Application configuration for ScamShield AI.

No secrets are hardcoded. The Flask secret key is read from the
SCAMSHIELD_SECRET_KEY environment variable, or generated once and stored
in instance/secret_key.txt on first run (this file is git-ignored).
Optional settings can also be placed in a .env file in the project folder
(see .env.example); real environment variables always take priority.
"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"


def _load_dotenv() -> None:
    """Read simple KEY=VALUE lines from an optional .env file. No extra package needed."""
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


_load_dotenv()


def _load_secret_key() -> str:
    env_key = os.environ.get("SCAMSHIELD_SECRET_KEY")
    if env_key:
        return env_key
    INSTANCE_DIR.mkdir(exist_ok=True)
    key_file = INSTANCE_DIR / "secret_key.txt"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    key_file.write_text(key, encoding="utf-8")
    return key


class Config:
    SECRET_KEY = _load_secret_key()
    DATABASE = str(INSTANCE_DIR / "scamshield.db")
    # --- Security settings ---
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024        # hard request limit (6 MB)
    MAX_IMAGE_BYTES = 5 * 1024 * 1024           # image file limit (5 MB)
    MAX_IMAGE_PIXELS = 25_000_000               # reject huge images (decompression-bomb protection)
    MAX_MESSAGE_CHARS = 5000
    MAX_URL_CHARS = 2048
    ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}
    SESSION_COOKIE_HTTPONLY = True              # the CSRF/session cookie is never readable by JavaScript
    SESSION_COOKIE_SAMESITE = "Lax"             # blocks cross-site form posts (extra CSRF protection)
    # Set SCAMSHIELD_COOKIE_SECURE=1 when the site is served over HTTPS.
    SESSION_COOKIE_SECURE = os.environ.get("SCAMSHIELD_COOKIE_SECURE") == "1"
    # --- Phase 2: AI models (override with environment variables if needed) ---
    MESSAGE_MODEL_ID = os.environ.get("SCAMSHIELD_MESSAGE_MODEL", "Horizon-Labs/phishing-scam-detector-base")
    URL_MODEL_ID = os.environ.get("SCAMSHIELD_URL_MODEL", "songhieng/TinyBERT-URL-Detection-1.0")
    MODEL_CACHE_DIR = os.environ.get("SCAMSHIELD_MODEL_CACHE", str(BASE_DIR / "model_cache"))
    HISTORY_PAGE_SIZE = 10
    RECENT_ACTIVITY_COUNT = 6
    # --- Phase 3: OCR and QR code detection ---
    # OCR engine: "auto" (Tesseract first, then EasyOCR), "tesseract" or "easyocr"
    OCR_ENGINE = os.environ.get("SCAMSHIELD_OCR_ENGINE", "auto").strip().lower()
    # Tesseract language codes (eng = English, hin = Hindi). Passed together as "eng+hin".
    OCR_TESSERACT_LANGUAGES = ("eng", "hin")
    # EasyOCR language codes (en = English, hi = Hindi).
    OCR_EASYOCR_LANGUAGES = ("en", "hi")
    # Optional explicit tesseract.exe path (otherwise common Windows folders and PATH are searched).
    TESSERACT_CMD = os.environ.get("SCAMSHIELD_TESSERACT_CMD", "")
    # Optional folder containing Tesseract language files (eng.traineddata, hin.traineddata).
    # Useful when the language data is kept outside "C:\Program Files\Tesseract-OCR\tessdata".
    TESSDATA_PREFIX = os.environ.get("SCAMSHIELD_TESSDATA_PREFIX", "")
    # EasyOCR downloads its models here on first use (inside the git-ignored model_cache folder).
    EASYOCR_MODEL_DIR = os.environ.get("SCAMSHIELD_EASYOCR_MODELS", str(BASE_DIR / "model_cache" / "easyocr"))
    MAX_QR_CODES = 5          # analyse at most this many QR codes found in one image
    MAX_URLS_IN_TEXT = 3      # check at most this many links found inside OCR text
