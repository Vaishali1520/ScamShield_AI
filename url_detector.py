"""URL detection using the real Hugging Face model (Phase 2).

Model : songhieng/TinyBERT-URL-Detection-1.0  (labels: legitimate, phishing)
The URL is only classified as text. It is NEVER opened or fetched.
This model reads URL strings; this app makes no claim that it understands Hindi.
"""
import model_loader
from services.detectors import url_warning_signs
from services.guidance import guidance

MODEL_KEY = "url"
EXPECTED_LABELS = frozenset({"legitimate", "phishing"})

LABEL_MAP = {
    "phishing": ("scam", "Potential Scam"),
    "legitimate": ("safe", "Likely Safe"),
}
LOW_CONFIDENCE = 0.60

DISCLAIMER = ("URL classification is not a guarantee of safety. A link marked 'Likely Safe' can still be harmful, "
              "and a flagged link can be a false alarm. Do not enter passwords or payment details unless you "
              "trust the site.")


def make_spec(model_id: str) -> model_loader.ModelSpec:
    return model_loader.ModelSpec(MODEL_KEY, "URL model", model_id, EXPECTED_LABELS)


def analyze_url(model_input: str, normalised_url: str) -> dict:
    """model_input: the URL string as the user typed it. normalised_url: validated URL with a scheme,
    used only for the extra indicators. Raises model_loader.ModelUnavailable if the model is not ready."""
    clf = model_loader.get_classifier(MODEL_KEY)
    out = clf.predict(model_input)
    probs = out["probabilities"]
    prediction = max(probs, key=probs.get)
    confidence = probs[prediction]
    verdict, label = LABEL_MAP[prediction]
    pct = f"{confidence * 100:.1f}%"
    explanation = {
        "phishing": f'The model classified this URL as "phishing" with {pct} confidence. Treat it as a potential scam and do not open it.',
        "legitimate": f'The model classified this URL as "legitimate" with {pct} confidence. This is not a guarantee that it is safe.',
    }[prediction]
    if confidence < LOW_CONFIDENCE:
        explanation += " The confidence is fairly low, so be extra careful."
    notes = []
    if out["truncated"]:
        notes.append(f"The URL is long, so only the first {out['tokens']} tokens were analysed by the model.")
    from urllib.parse import urlparse
    return {
        "verdict": verdict,
        "label": label,
        "is_demo": False,
        "model_prediction": prediction,
        "model_id": model_loader.get_status(MODEL_KEY)["model_id"],
        "confidence": confidence,
        "probabilities": probs,
        "explanation": explanation,
        "indicators": url_warning_signs(normalised_url),
        "indicators_note": "Found by simple URL-shape checks, not by the AI model.",
        "domain": (urlparse(normalised_url).hostname or "").lower(),
        "url_opened": False,
        "notes": notes,
        "truncated": out["truncated"],
        "notice": DISCLAIMER,
        # Phase 4: fixed safety advice (NOT produced by the model, labelled as such on the website)
        **guidance(verdict, "url"),
    }
