"""Rule-based helper checks shared by the detectors (NOT AI models).

Phase 1 used this file as a demo placeholder. Since Phase 2 the Message and URL
scanners use real AI models (message_detector.py, url_detector.py) and since
Phase 3 the Screenshot and QR scanners use real OCR / QR decoding
(ocr_engine.py, qr_detector.py) followed by those same models
(content_analyzer.py). That demo placeholder code has been removed.

What remains here are the simple keyword and URL-shape checks that add EXTRA
"important suspicious indicators". They are always labelled as not coming from
the AI model.

Safety rule: submitted URLs and QR links are NEVER opened or fetched.
"""
import re
from urllib.parse import urlparse

SCAM_KEYWORDS_EN = [
    "urgent", "otp", "kyc", "lottery", "winner", "you have won", "prize", "claim now",
    "account blocked", "account suspended", "verify your account", "click here",
    "free gift", "congratulations", "bank details", "password", "pan card", "refund",
    "limited time", "act now", "customs fee", "processing fee",
]
SCAM_KEYWORDS_HI = [
    "तुरंत", "ओटीपी", "केवाईसी", "लॉटरी", "इनाम", "जीत", "खाता बंद", "खाता ब्लॉक",
    "यहाँ क्लिक", "यहां क्लिक", "पासवर्ड", "बैंक", "पैन कार्ड", "रिफंड", "मुफ़्त", "बधाई",
]
URL_SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "shorturl.at"}
RISKY_TLDS = {"xyz", "top", "click", "tk", "ml", "ga", "cf", "gq", "work", "zip", "loan", "icu"}
URL_WORDS = ["login", "verify", "secure", "update", "account", "bank", "wallet", "free", "bonus", "kyc", "otp"]
URL_RE = re.compile(r"(https?://\S+|www\.\S+)", re.IGNORECASE)


def detect_language(text: str) -> str:
    """Rough script check (Devanagari vs Latin) used only as an extra label."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "Unknown"
    deva = sum(1 for c in letters if "\u0900" <= c <= "\u097F")
    ratio = deva / len(letters)
    if ratio > 0.7:
        return "Hindi"
    if ratio < 0.05:
        return "English"
    return "Mixed (Hindi + English)"


def message_warning_signs(text: str):
    """Simple keyword checks. Returns (reasons, links). NOT an AI model."""
    lowered = text.lower()
    reasons = []
    for kw in SCAM_KEYWORDS_EN:
        if re.search(r"\b" + re.escape(kw) + r"\b", lowered):
            reasons.append(f'Contains the common scam phrase "{kw}"')
    for kw in SCAM_KEYWORDS_HI:
        if kw in text:
            reasons.append(f'Contains the common scam phrase "{kw}"')
    links = URL_RE.findall(text)
    if links:
        reasons.append(f"Contains {len(links)} link(s) - links were NOT opened")
    return reasons, links


def url_warning_signs(url: str):
    """Simple lexical URL checks. Returns a list of reasons. NOT an AI model. The URL is never requested."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    reasons = []
    if parsed.scheme == "http":
        reasons.append("Does not use HTTPS (connection is not encrypted)")
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
        reasons.append("Uses a raw IP address instead of a domain name")
    if "@" in url.split("//", 1)[-1].split("/", 1)[0]:
        reasons.append('Contains "@" in the address, which can hide the real destination')
    if host in URL_SHORTENERS:
        reasons.append("Uses a link-shortening service that hides the real destination")
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in RISKY_TLDS:
        reasons.append(f'Uses a domain ending (".{tld}") often seen in throwaway sites')
    if host.count("-") >= 3:
        reasons.append("Domain contains many hyphens")
    if host.count(".") >= 4:
        reasons.append("Domain has many sub-domains")
    if len(url) > 100:
        reasons.append("URL is unusually long")
    if host.startswith("xn--") or ".xn--" in host:
        reasons.append("Domain uses punycode (can imitate look-alike characters)")
    found = [w for w in URL_WORDS if w in (host + parsed.path).lower()]
    if len(found) >= 2:
        reasons.append("Contains several sensitive words: " + ", ".join(found[:4]))
    return reasons
