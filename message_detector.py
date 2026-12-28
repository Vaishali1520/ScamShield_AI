"""Message detection using the real Hugging Face model (Phase 2).

Model : Horizon-Labs/phishing-scam-detector-base  (labels: fraud, spam, legitimate)
Output: real softmax probabilities from the model. Nothing here invents a score.
"""
import model_loader
from services.detectors import detect_language, message_warning_signs
from services.guidance import guidance

MODEL_KEY = "message"
EXPECTED_LABELS = frozenset({"fraud", "spam", "legitimate"})

# model label -> (website verdict stored in DB, text shown on the website)
LABEL_MAP = {
    "fraud": ("scam", "Potential Scam"),
    "spam": ("suspicious", "Suspicious"),
    "legitimate": ("safe", "Likely Safe"),
}
LOW_CONFIDENCE = 0.60   # only adds a note to the explanation; never changes the model's label

DISCLAIMER = ("AI predictions can be wrong. Never share OTPs, PINs or passwords, and verify with the "
              "organisation through its official app, website or phone number.")


def make_spec(model_id: str) -> model_loader.ModelSpec:
    return model_loader.ModelSpec(MODEL_KEY, "Message model", model_id, EXPECTED_LABELS)


def _explain(prediction: str, confidence: float) -> str:
    pct = f"{confidence * 100:.1f}%"
    base = {
        "fraud": f'The model classified this message as "fraud" with {pct} confidence. Treat it as a potential scam.',
        "spam": f'The model classified this message as "spam" with {pct} confidence. It may be unwanted or suspicious.',
        "legitimate": f'The model classified this message as "legitimate" with {pct} confidence. It looks likely safe.',
    }[prediction]
    if confidence < LOW_CONFIDENCE:
        base += " The confidence is fairly low, so be extra careful and double-check the sender."
    return base


def analyze_message(text: str) -> dict:
    """Run the real model on the message. Raises model_loader.ModelUnavailable if the model is not ready."""
    clf = model_loader.get_classifier(MODEL_KEY)
    out = clf.predict(text)
    probs = out["probabilities"]
    prediction = max(probs, key=probs.get)
    confidence = probs[prediction]
    verdict, label = LABEL_MAP[prediction]

    indicators, links = message_warning_signs(text)
    language = detect_language(text)
    notes = []
    if out["truncated"]:
        notes.append(f"The message is long, so only the first {out['tokens']} tokens were analysed by the model.")
    if language != "English":
        notes.append("Hindi and mixed-language results depend on how well the model was trained on that language.")
    return {
        "verdict": verdict,
        "label": label,
        "is_demo": False,
        "model_prediction": prediction,
        "model_id": clf_model_id(),
        "confidence": confidence,
        "probabilities": probs,
        "explanation": _explain(prediction, confidence),
        "indicators": indicators,
        "indicators_note": "Found by simple keyword checks, not by the AI model.",
        "language": language,
        "links_found": links[:5],
        "notes": notes,
        "truncated": out["truncated"],
        "notice": DISCLAIMER,
        # Phase 4: fixed safety advice (NOT produced by the model, labelled as such on the website)
        **guidance(verdict, "message"),
    }


def clf_model_id() -> str:
    return model_loader.get_status(MODEL_KEY)["model_id"]
