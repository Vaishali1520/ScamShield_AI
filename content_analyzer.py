"""Automatic security analysis of extracted content (Phase 3).

Extracted OCR text and QR payloads are sent to the existing Phase 2 AI models:
  * a link (http/https or www.) -> url_detector (URL model)
  * any other text             -> message_detector (message model)
When both are present they are analysed separately and every result is listed.
The overall result is the most serious individual result.
Links are only classified as text - they are NEVER opened, visited or fetched.
"""
import re

import message_detector
import url_detector
from config import Config
from services.detectors import URL_RE
from services.guidance import guidance
from services.validators import ValidationError, validate_message, validate_url

URL_ONLY_RE = re.compile(r"^(https?://\S+|www\.\S+)$", re.IGNORECASE)
SEVERITY = {"scam": 3, "suspicious": 2, "safe": 1, "not_analyzed": 0}
VERDICT_TEXT = {"scam": "Potential Scam", "suspicious": "Suspicious", "safe": "Likely Safe"}

SCREENSHOT_NOTICE = (
    "The text was read by OCR, which can misread characters, and then classified by AI models that can be "
    "wrong. Check the extracted text below and never share OTPs, PINs or passwords."
)
QR_NOTICE = (
    "QR content was decoded locally and classified by AI models that can be wrong. No link was opened or "
    "visited. Treat unexpected QR codes with caution."
)


def classify_content(content) -> str:
    """Return "url" when the whole content is a single link, otherwise "text"."""
    text = (content or "").strip()
    if text and URL_ONLY_RE.match(text):
        return "url"
    return "text"


def extract_urls(text) -> list:
    """Find links inside a longer text (used to check them separately with the URL model)."""
    urls = []
    for match in URL_RE.findall(text or ""):
        candidate = match.rstrip(".,;:!?)]}>\"'")
        if candidate and candidate not in urls:
            urls.append(candidate)
    return urls


def _not_analysed_item(content_type: str, content: str, reasons: list) -> dict:
    item = {"content_type": content_type, "content": content, "analyzed": False, "is_demo": False,
            "verdict": "not_analyzed", "label": "Not analysed", "reasons": list(reasons)}
    if content_type == "url":
        item["url_opened"] = False
    return item


def analyze_text_content(content: str) -> dict:
    """Analyse plain text with the real message model (Phase 2)."""
    text = (content or "").strip()
    try:
        validated = validate_message(text, Config.MAX_MESSAGE_CHARS)
    except ValidationError as err:
        return _not_analysed_item("text", text, [str(err)])
    result = message_detector.analyze_message(validated)
    result.update({"content_type": "text", "content": text, "analyzed": True})
    return result


def analyze_url_content(content: str) -> dict:
    """Analyse a link with the real URL model (Phase 2). The link is never opened."""
    raw = (content or "").strip()
    try:
        normalised = validate_url(raw, Config.MAX_URL_CHARS)
    except ValidationError as err:
        return _not_analysed_item("url", raw, [str(err)])
    result = url_detector.analyze_url(raw, normalised)
    result.update({"content_type": "url", "content": raw, "analyzed": True})
    return result


def analyze_extracted_text(text: str) -> list:
    """Analyses for reviewed OCR text: the message model for the text itself, plus the
    URL model for every link found inside it (analysed separately)."""
    cleaned = (text or "").strip()
    analyses = []
    if classify_content(cleaned) == "url":
        analyses.append(analyze_url_content(cleaned))
    else:
        analyses.append(analyze_text_content(cleaned))
        for url in extract_urls(cleaned)[:Config.MAX_URLS_IN_TEXT]:
            analyses.append(analyze_url_content(url))
    return analyses


def analyze_qr_items(items) -> list:
    """Analyses for decoded QR payloads: each payload is analysed separately
    (links with the URL model, normal text with the message model)."""
    analyses = []
    for item in items:
        content = (item.get("content") if isinstance(item, dict) else str(item)) or ""
        if classify_content(content) == "url":
            analyses.append(analyze_url_content(content))
        else:
            analyses.append(analyze_text_content(content))
    return analyses


def aggregate(analyses, **extra) -> dict:
    """Combine separate analyses into one result. The overall verdict is the most serious one."""
    analyzed = [item for item in analyses if item.get("analyzed")]

    def rank(index):
        item = analyses[index]
        return ((SEVERITY.get(item.get("verdict"), 0), item.get("confidence") or 0.0)
                if item.get("analyzed") else (-1, 0.0))

    result = {"is_demo": False, "analyses": analyses}
    if "extracted_text" in extra:
        result["extracted_text"] = extra.pop("extracted_text")
    if not analyzed:
        reasons = []
        for item in analyses:
            reasons.extend(item.get("reasons") or [])
        result.update({"verdict": "not_analyzed", "label": extra.pop("label", "Not analysed"),
                       "reasons": reasons or ["The extracted content could not be analysed."]})
        result.update(guidance("not_analyzed", extra.get("scan_kind") or "message"))
        result.update(extra)
        return result

    primary_index = max(range(len(analyses)), key=rank)
    primary = analyses[primary_index]
    overall = max((item["verdict"] for item in analyzed), key=lambda v: SEVERITY.get(v, 0))
    notes = list(primary.get("notes") or [])
    if len(analyzed) > 1:
        notes.insert(0, f"{len(analyzed)} separate analyses were run (one for each piece of extracted content). "
                        "The overall result is the most serious one; every individual result is listed below.")
    result.update({
        "verdict": overall, "label": VERDICT_TEXT.get(overall, "Not analysed"),
        "model_prediction": primary.get("model_prediction"), "model_id": primary.get("model_id"),
        "confidence": primary.get("confidence"), "probabilities": primary.get("probabilities"),
        "explanation": primary.get("explanation"), "indicators": list(primary.get("indicators") or []),
        "indicators_note": primary.get("indicators_note"), "language": primary.get("language"),
        "notes": notes, "primary_index": primary_index,
    })
    for key in ("domain", "url_opened", "links_found", "truncated"):
        if primary.get(key) is not None:
            result[key] = primary[key]
    if "url_opened" not in result and any(item.get("content_type") == "url" for item in analyses):
        result["url_opened"] = False  # at least one link was classified (as text only); none was opened
    # Phase 4: fixed safety advice for the overall category and scan kind (NOT produced by the model)
    result.update(guidance(overall, extra.get("scan_kind") or "message"))
    result.update(extra)
    return result


def not_analysed_result(label: str, reasons: list, notice: str = "", **extra) -> dict:
    """Result used when nothing could be analysed (e.g. no QR code found). Nothing is invented."""
    data = {"is_demo": False, "verdict": "not_analyzed", "label": label, "reasons": list(reasons),
            "analyses": [], "extracted_text": None, "notice": notice}
    data.update(guidance("not_analyzed", extra.get("scan_kind") or "message"))
    data.update(extra)
    return data


def minimal_storage(result: dict) -> dict:
    """Non-personal details for the database: no OCR text, no QR content;
    links keep only the domain (no path or query)."""
    keep = ("verdict", "label", "model_prediction", "model_id", "confidence", "probabilities",
            "language", "url_opened", "explanation", "indicators", "indicators_note",
            "recommended_action", "recommended_steps", "guidance_note")
    data = {k: result[k] for k in keep if k in result}
    items = []
    for item in result.get("analyses") or []:
        entry = {k: item[k] for k in ("content_type", "analyzed", "verdict", "label", "model_prediction",
                                      "model_id", "confidence", "probabilities", "language", "domain",
                                      "url_opened") if k in item}
        if item.get("reasons"):
            entry["reasons"] = list(item["reasons"])[:3]
        items.append(entry)
    data["analyses"] = items
    if result.get("ocr"):
        ocr = result["ocr"]
        data["ocr"] = {k: ocr.get(k) for k in ("engine_used", "languages_used", "languages_missing")}
    if result.get("qr"):
        qr = result["qr"]
        data["qr"] = {k: qr.get(k) for k in ("found", "count", "backends_used")}
    return data
