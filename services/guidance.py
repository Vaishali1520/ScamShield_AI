"""Recommended safety action shown with every scan result (Phase 4).

IMPORTANT HONESTY RULE: this text is NOT produced by the AI models. It is fixed,
rule-based advice chosen only from the final detection category and the type of
content (message, URL, screenshot or QR code). The website labels it as general
guidance so it is never confused with the model's own prediction, confidence,
explanation or suspicious indicators.
"""

GUIDANCE_NOTE = ("General safety advice from ScamShield AI, chosen from the detection category and content "
                 "type. It is not produced by the AI model.")

KINDS = ("message", "url", "screenshot", "qr")
VERDICTS = ("scam", "suspicious", "safe", "not_analyzed")

_ACTIONS = {
    ("scam", "message"): (
        "Do not reply, call any number in the message, open any link or share OTPs, PINs, passwords or bank details.",
        [
            "Delete the message and report/block the sender in the app.",
            "Contact the organisation only through its official app, website or phone number that you find yourself.",
            "If you already shared details or paid, contact your bank immediately and report it.",
        ],
    ),
    ("scam", "url"): (
        "Do not open this link and do not enter passwords, OTPs, PINs or payment details on it.",
        [
            "Close the page without clicking anything in it.",
            "Reach the organisation through its official app or by typing its address yourself.",
            "If you already entered details, change the affected password and contact your bank.",
        ],
    ),
    ("scam", "screenshot"): (
        "Treat this screenshot as a potential scam: do not reply, call the shown number, open any link or share "
        "OTPs, PINs, passwords or bank details.",
        [
            "If the screenshot came from a message or app, delete it and report/block the sender.",
            "Check the claim only through the organisation's official app, website or phone number.",
            "If you already shared details or paid, contact your bank immediately and report it.",
        ],
    ),
    ("scam", "qr"): (
        "Do not open the link or use the details from this QR code, and do not share OTPs, PINs, passwords or "
        "payment details.",
        [
            "Close the page or app that the QR code opened (if any).",
            "Check the organisation through its official app, website or phone number before scanning or paying.",
            "Scammers can place fake QR stickers over real ones - be extra careful with payment QR codes.",
        ],
    ),
    ("suspicious", "message"): (
        "Be careful with this message. Do not share OTPs, PINs, passwords or bank details and verify the sender "
        "before acting.",
        [
            "Check the sender through official channels that you find yourself.",
            "Do not click links or call numbers in the message until it is verified.",
            "When in doubt, delete or report the message.",
        ],
    ),
    ("suspicious", "url"): (
        "Be careful with this link. Do not enter passwords, OTPs, PINs or payment details until you have verified "
        "the website.",
        [
            "Use the organisation's official app or type its address yourself instead.",
            "Check the domain carefully for small spelling differences.",
            "Never share OTPs, PINs, passwords or card details on a link you are unsure about.",
        ],
    ),
    ("suspicious", "screenshot"): (
        "Be careful with the content of this screenshot. Verify the sender and the claim before replying, paying "
        "or opening any link.",
        [
            "Contact the organisation only through its official app, website or phone number.",
            "Do not share OTPs, PINs, passwords or bank details.",
            "Remember that screenshots can be edited or faked.",
        ],
    ),
    ("suspicious", "qr"): (
        "Be careful with this QR code. Do not pay or share personal details until you have verified where it leads.",
        [
            "Scan only QR codes from trusted places (check for stickers placed over the original code).",
            "Check the domain shown by your phone before opening it.",
            "Never share OTPs, PINs, passwords or card details from a QR link.",
        ],
    ),
    ("safe", "message"): (
        "No strong scam signals were found, but AI can be wrong. Stay careful: never share OTPs, PINs or passwords "
        "and verify before you pay or act.",
        [
            "Check the sender and the claim through the organisation's official app, website or phone number.",
            "Do not share OTPs, PINs, passwords or bank details with anyone who contacts you first.",
            "When in doubt, do not click, call or pay.",
        ],
    ),
    ("safe", "url"): (
        "This link looks likely safe, but the result is not a guarantee. Only enter details if you trust the site.",
        [
            "Check the domain carefully for small spelling differences.",
            "Do not enter passwords, OTPs, PINs or card details on a page reached from an unexpected message.",
            "Use the organisation's official app or a bookmark when in doubt.",
        ],
    ),
    ("safe", "screenshot"): (
        "No strong scam signals were found in this screenshot, but OCR and AI can be wrong. Check the extracted text "
        "and still verify the sender before acting.",
        [
            "Re-read the extracted text below - OCR can misread characters.",
            "Check the sender and the claim through the organisation's official app, website or phone number.",
            "Never share OTPs, PINs, passwords or bank details.",
        ],
    ),
    ("safe", "qr"): (
        "No strong scam signals were found in this QR content, but AI can be wrong. Check where the code leads "
        "before opening or paying.",
        [
            "Read the decoded content carefully before opening anything.",
            "Check the domain shown by your phone before entering details.",
            "Never share OTPs, PINs, passwords or bank details from a QR link.",
        ],
    ),
    ("not_analyzed", "message"): (
        "No content was analysed, so no safety judgement can be made.",
        [
            "Check the content is readable, then try the scan again.",
            "Never share OTPs, PINs, passwords or bank details.",
        ],
    ),
    ("not_analyzed", "url"): (
        "This link could not be analysed, so no safety judgement can be made.",
        [
            "Check that the address is complete and try again.",
            "Do not open a link you are unsure about - use the official app or website instead.",
            "Never enter passwords, OTPs, PINs or card details on an unverified page.",
        ],
    ),
    ("not_analyzed", "screenshot"): (
        "No readable text was found or analysed, so no safety judgement can be made.",
        [
            "Use a clearer image or choose another OCR engine, then extract the text again.",
            "If OCR still fails, type or paste the text into the Message Scanner.",
            "Never share OTPs, PINs, passwords or bank details.",
        ],
    ),
    ("not_analyzed", "qr"): (
        "No readable QR code was found, so no safety judgement can be made.",
        [
            "Use a clearer, closer or less blurred photo of the QR code and try again.",
            "If the code still cannot be read, treat it with caution and do not guess its content.",
            "Never share OTPs, PINs, passwords or bank details.",
        ],
    ),
}


def guidance(verdict: str, content_type: str = "") -> dict:
    """Return the fixed safety advice for a verdict and content type.

    Keys: recommended_action (str), recommended_steps (list of str), guidance_note (str).
    """
    kind = content_type if content_type in KINDS else "message"
    category = verdict if verdict in VERDICTS else "not_analyzed"
    action, steps = _ACTIONS.get((category, kind)) or _ACTIONS[(category, "message")]
    return {"recommended_action": action, "recommended_steps": list(steps), "guidance_note": GUIDANCE_NOTE}


def recommended_action(verdict: str, content_type: str = "") -> str:
    return guidance(verdict, content_type)["recommended_action"]
