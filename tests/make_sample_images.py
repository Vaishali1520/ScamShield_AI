"""Generate the safe sample images used by the Phase 3 tests and the testing guide.

Run from the project folder (virtual environment active):
    python tests/make_sample_images.py

It writes PNG/JPG/WEBP sample screenshots and QR code images into tests/assets/:
  screenshot_en.png/.jpg       English scam-style screenshot (no QR code)
  qr_url.png                   QR code containing a reserved example.com link
  qr_text.png                  QR code containing normal text
  qr_multi.png                 two QR codes in one image (one link + one text)
  no_qr.png                    plain image without any QR code
and, when tests/make_sample_images.ps1 has been run on Windows, it also converts
screenshot_hi.png and screenshot_mixed.png to JPG and WEBP.

All texts and links are harmless samples: example.com is reserved for documentation
and no link is ever opened.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import qrcode

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"

EN_LINES = [
    "URGENT: Your bank account will be blocked today.",
    "Update your KYC immediately at",
    "http://kyc-update.example.com/verify",
]
NO_QR_LINES = [
    "This is a normal picture of a receipt.",
    "There is no QR code in this image.",
]
QR_URL_DATA = "https://login-verify.example.com/account"
QR_TEXT_DATA = "Your OTP is 123456. Do not share it with anyone."


def _font(size: int):
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        for folder in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu")):
            candidate = folder / name
            if candidate.is_file():
                return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def make_text_image(lines, path: Path, width=900, height=330, size=30):
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font = _font(size)
    y = 30
    for line in lines:
        draw.text((30, y), line, fill=(20, 20, 20), font=font)
        y += size + 26
    img.save(path)
    return img


def make_qr(data: str) -> Image.Image:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def make_multi_qr(path: Path):
    first, second = make_qr(QR_URL_DATA), make_qr(QR_TEXT_DATA)
    gap, margin = 70, 30
    width = first.width + gap + second.width + 2 * margin
    height = max(first.height, second.height) + 2 * margin
    canvas = Image.new("RGB", (width, height), "white")
    canvas.paste(first, (margin, margin))
    canvas.paste(second, (margin + first.width + gap, margin))
    canvas.save(path)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    en = make_text_image(EN_LINES, ASSETS / "screenshot_en.png", 940, 330, 30)
    en.save(ASSETS / "screenshot_en.jpg", "JPEG", quality=92)
    make_text_image(NO_QR_LINES, ASSETS / "no_qr.png", 760, 220, 28)
    make_qr(QR_URL_DATA).save(ASSETS / "qr_url.png")
    make_qr(QR_TEXT_DATA).save(ASSETS / "qr_text.png")
    make_multi_qr(ASSETS / "qr_multi.png")

    hi_png, mixed_png = ASSETS / "screenshot_hi.png", ASSETS / "screenshot_mixed.png"
    if hi_png.is_file():
        Image.open(hi_png).convert("RGB").save(ASSETS / "screenshot_hi.jpg", "JPEG", quality=92)
    if mixed_png.is_file():
        Image.open(mixed_png).convert("RGB").save(ASSETS / "screenshot_mixed.webp", "WEBP", quality=92)

    for name in sorted(p.name for p in ASSETS.iterdir() if p.is_file()):
        print("asset:", name, (ASSETS / name).stat().st_size, "bytes")
    if not hi_png.is_file():
        print("Note: run tests\\make_sample_images.ps1 once on Windows to create the Hindi samples.")


if __name__ == "__main__":
    main()
