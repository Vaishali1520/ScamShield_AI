"""Input validation helpers. Every function raises ValidationError with a user-friendly text."""
import io
import ipaddress
from urllib.parse import urlparse

from PIL import Image, UnidentifiedImageError


class ValidationError(ValueError):
    """Raised when user input is not acceptable."""


def validate_message(text, max_chars: int) -> str:
    if not isinstance(text, str):
        raise ValidationError("Please enter a message to analyse.")
    text = text.strip()
    if not text:
        raise ValidationError("The message is empty. Please paste or type some text.")
    if len(text) < 5:
        raise ValidationError("The message is too short to analyse (minimum 5 characters).")
    if len(text) > max_chars:
        raise ValidationError(f"The message is too long. Maximum allowed is {max_chars} characters.")
    return text


def validate_url(raw, max_chars: int) -> str:
    """Validate and normalise a URL. The URL is NEVER opened or fetched."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("Please enter a URL to analyse.")
    raw = raw.strip()
    if len(raw) > max_chars:
        raise ValidationError(f"The URL is too long. Maximum allowed is {max_chars} characters.")
    if any(ch.isspace() for ch in raw):
        raise ValidationError("A URL cannot contain spaces. Please check what you pasted.")
    candidate = raw if "://" in raw else "http://" + raw
    try:
        parsed = urlparse(candidate)
        host = parsed.hostname
    except ValueError:
        raise ValidationError("This does not look like a valid URL.")
    if parsed.scheme not in ("http", "https"):
        raise ValidationError("Only http:// and https:// URLs are supported.")
    if not host:
        raise ValidationError("This does not look like a valid URL (no domain found).")
    is_ip = True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        is_ip = False
    if not is_ip and "." not in host:
        raise ValidationError("This does not look like a valid URL (domain must contain a dot, e.g. example.com).")
    return candidate


def validate_image(file_storage, max_bytes: int, allowed_formats, max_pixels: int = 25_000_000):
    """Check an uploaded image. Returns (raw_bytes, PIL format). Nothing is saved to disk.

    The file name is only checked for presence; it is never used for a folder or file path,
    so a name like "../../evil.png" cannot travel anywhere. The image is inspected in memory,
    its real format is checked and huge dimensions are rejected before any decoding work."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise ValidationError("Please choose an image file first.")
    data = file_storage.read(max_bytes + 1)
    if not data:
        raise ValidationError("The uploaded file is empty.")
    if len(data) > max_bytes:
        raise ValidationError(f"The image is too large. Maximum size is {max_bytes // (1024 * 1024)} MB.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            width, height = img.size
            if width <= 0 or height <= 0:
                raise ValidationError("This file is not a valid image. Please upload a PNG, JPG/JPEG or WEBP file.")
            if max_pixels and width * height > max_pixels:
                raise ValidationError(
                    "This image is too large in dimensions. Please upload a smaller screenshot "
                    f"(at most {max_pixels // 1_000_000} megapixels).")
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OverflowError,
            OSError, SyntaxError, ValueError):
        raise ValidationError("This file is not a valid image. Please upload a PNG, JPG/JPEG or WEBP file.")
    if fmt not in allowed_formats:
        raise ValidationError("Unsupported image type. Please upload a PNG, JPG/JPEG or WEBP file.")
    return data, fmt
