"""Image loading and OpenCV preprocessing for OCR and QR code detection (Phase 3).

Pillow is used to open uploaded images safely (EXIF rotation, transparency).
OpenCV is used for the preprocessing that helps OCR and QR decoding: grayscale,
contrast, upscaling, denoising, thresholding and inverting dark-mode screenshots.
If OpenCV is not installed the functions fall back to simple Pillow steps and
say so in the returned "steps" list - nothing pretends OpenCV was used.
"""
import io

from PIL import Image, ImageFilter, ImageOps, ImageStat

from config import Config

try:  # OpenCV is required for Phase 3 (see requirements.txt) but the app must
    # still start, and report clearly, when it is missing.
    import cv2
    import numpy as np
except Exception:  # pragma: no cover - exercised only when OpenCV is missing
    cv2 = None
    np = None

MAX_UPSCALE = 2.0
MIN_WIDTH_FOR_OCR = 1000
MIN_WIDTH_FOR_QR = 600


def opencv_available() -> bool:
    return cv2 is not None and np is not None


def opencv_status() -> dict:
    if not opencv_available():
        return {
            "available": False,
            "version": None,
            "message": ("OpenCV (opencv-python-headless) is not installed. Preprocessing uses a simpler "
                        "Pillow fallback and OpenCV QR decoding is unavailable. Run setup.bat to install it."),
        }
    version = getattr(cv2, "__version__", "unknown")
    return {"available": True, "version": version,
            "message": f"OpenCV {version} is available for image preprocessing."}


def load_image(data: bytes) -> Image.Image:
    """Decode uploaded bytes into an upright RGB Pillow image (transparency flattened on white).
    Raises ValueError when the bytes cannot be read as an image."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            # Refuse huge images before decoding pixels into memory (decompression-bomb guard).
            if img.width * img.height > Config.MAX_IMAGE_PIXELS:
                raise ValueError("The image dimensions are too large to process.")
            img.load()
            img = ImageOps.exif_transpose(img)
            if img.mode == "P":
                img = img.convert("RGBA" if "transparency" in img.info else "RGB")
            if img.mode in ("RGBA", "LA"):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[3])
                return background
            return img.convert("RGB")
    except Exception as exc:
        raise ValueError(f"Could not read the image ({type(exc).__name__}).") from exc


def _pil_to_bgr(img: Image.Image):
    return cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR)


def _is_dark(image_gray: Image.Image) -> bool:
    mean = ImageStat.Stat(image_gray.resize((32, 32))).mean[0]
    return mean < 110


def preprocess_for_ocr(image: Image.Image) -> dict:
    """Build OCR-friendly versions of a screenshot.

    Returns {"steps": [...], "variants": [(name, PIL.Image), ...]}.
    The first variant is the primary one; the others are fallbacks that the OCR
    engines try when the primary one yields no readable text.
    """
    rgb = image.convert("RGB")
    if not opencv_available():
        return _preprocess_for_ocr_pillow(rgb)

    steps = [f"loaded {rgb.width}x{rgb.height} RGB image"]
    bgr = _pil_to_bgr(rgb)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    steps.append("converted to grayscale")

    # 1. Dark-mode screenshots: bright text on a dark background becomes dark on light.
    if float(gray.mean()) < 110:
        gray = cv2.bitwise_not(gray)
        steps.append("inverted dark background (light text on dark background)")
    else:
        steps.append("kept normal background (dark text on light background)")

    # 2. Upscale small screenshots so letters are large enough for OCR.
    if gray.shape[1] < MIN_WIDTH_FOR_OCR:
        scale = min(MAX_UPSCALE, MIN_WIDTH_FOR_OCR / float(gray.shape[1]))
        if scale > 1.05:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            steps.append(f"upscaled {scale:.2f}x to {gray.shape[1]}x{gray.shape[0]}")

    # 3. Remove noise and improve local contrast.
    gray = cv2.bilateralFilter(gray, 5, 50, 50)
    steps.append("denoised (bilateral filter)")
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    steps.append("improved contrast (CLAHE)")

    variants = [("processed_gray", Image.fromarray(gray))]

    # 4. Binarised fallbacks (helpful with uneven lighting or compression noise).
    block = max(15, min(51, (min(gray.shape[:2]) // 40) | 1))  # odd block size
    adaptive = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 15
    )
    variants.append(("adaptive_threshold", Image.fromarray(adaptive)))
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(("otsu_threshold", Image.fromarray(otsu)))
    steps.append("prepared binarised fallback variants (adaptive threshold, Otsu threshold)")
    return {"steps": steps, "variants": variants}


def _preprocess_for_ocr_pillow(rgb: Image.Image) -> dict:
    steps = [f"loaded {rgb.width}x{rgb.height} RGB image",
             "OpenCV is not installed: using Pillow fallback preprocessing"]
    gray = ImageOps.grayscale(rgb)
    if _is_dark(gray):
        gray = ImageOps.invert(gray)
        steps.append("inverted dark background")
    if gray.width < MIN_WIDTH_FOR_OCR:
        scale = min(MAX_UPSCALE, MIN_WIDTH_FOR_OCR / float(gray.width))
        if scale > 1.05:
            gray = gray.resize((int(gray.width * scale), int(gray.height * scale)), Image.LANCZOS)
            steps.append(f"upscaled {scale:.2f}x")
    gray = ImageOps.autocontrast(gray).filter(ImageFilter.MedianFilter(3))
    steps.append("grayscale, contrast and denoise with Pillow")
    binary = gray.point(lambda p: 255 if p > 140 else 0)
    steps.append("prepared binarised fallback variant")
    return {"steps": steps, "variants": [("processed_gray", gray), ("binary", binary)]}


def prepare_qr_variants(image: Image.Image) -> list:
    """Return [(name, PIL.Image)] variants to try when decoding QR codes.

    Different variants (original colour, grayscale, enlarged, sharpened/threshold)
    often succeed where a single pass of the decoder does not.
    """
    rgb = image.convert("RGB")
    variants = [("original", rgb)]
    if not opencv_available():
        gray = ImageOps.grayscale(rgb)
        variants.append(("grayscale", gray))
        if min(rgb.size) < MIN_WIDTH_FOR_QR:
            scale = min(MAX_UPSCALE, MIN_WIDTH_FOR_QR / float(min(rgb.size)))
            if scale > 1.05:
                big = gray.resize((int(gray.width * scale), int(gray.height * scale)), Image.LANCZOS)
                variants.append((f"upscaled_{scale:.2f}x", big))
        return variants

    bgr = _pil_to_bgr(rgb)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    variants.append(("grayscale", Image.fromarray(gray)))
    if min(gray.shape[:2]) < MIN_WIDTH_FOR_QR:
        scale = min(MAX_UPSCALE, MIN_WIDTH_FOR_QR / float(min(gray.shape[:2])))
        if scale > 1.05:
            big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            variants.append((f"upscaled_{scale:.2f}x", Image.fromarray(big)))
    blur = cv2.GaussianBlur(gray, (0, 0), 3)
    sharp = cv2.addWeighted(gray, 1.5, blur, -0.5, 0)
    _, otsu = cv2.threshold(sharp, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(("sharpened_otsu", Image.fromarray(otsu)))
    return variants
