"""Model loading for ScamShield AI (Phase 2).

Rules this module follows:
  * Each model is loaded ONCE and kept in memory (never reloaded per scan).
  * Loading runs in a background thread, so the website stays usable while a
    model downloads or loads. The first run downloads the model from Hugging
    Face and caches it locally in the model_cache folder.
  * If a model cannot be loaded, its state becomes "error" with a clear message.
    There is NO fallback to fake or rule-based detection. Other models keep working.
  * Inference is CPU-only.
"""
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

log = logging.getLogger("scamshield.models")

STATE_NOT_LOADED = "not_loaded"
STATE_LOADING = "loading"
STATE_READY = "ready"
STATE_ERROR = "error"

MAX_TOKENS_CAP = 512


class ModelUnavailable(RuntimeError):
    """Raised when a scan needs a model that is not ready. Carries the model state."""

    def __init__(self, message: str, state: str):
        super().__init__(message)
        self.state = state


class ModelLabelError(RuntimeError):
    """Raised when a model's labels are not the ones this app knows how to map."""


@dataclass
class ModelSpec:
    key: str
    title: str
    model_id: str
    expected_labels: frozenset


@dataclass
class ModelHandle:
    spec: ModelSpec
    state: str = STATE_NOT_LOADED
    message: str = ""
    classifier: object = None
    thread: threading.Thread = field(default=None, repr=False)


class Classifier:
    """Wraps a Hugging Face tokenizer + sequence-classification model (CPU)."""

    def __init__(self, tokenizer, model, labels: dict, max_tokens: int):
        self.tokenizer = tokenizer
        self.model = model
        self.labels = labels            # {class_index: normalised_label}
        self.max_tokens = max_tokens
        # CPU inference runs one prediction at a time so two scans cannot fight over the CPU.
        self._predict_lock = threading.Lock()

    def predict(self, text: str) -> dict:
        """Return real model output: {'probabilities': {label: p}, 'truncated': bool, 'tokens': int}."""
        import torch

        with self._predict_lock:
            # Tokenize once; keep the first max_tokens so long text is handled in a single pass.
            enc = self.tokenizer(text, truncation=False, add_special_tokens=True, verbose=False)
            full_len = len(enc["input_ids"])
            truncated = full_len > self.max_tokens
            if truncated:
                enc = {key: value[:self.max_tokens] for key, value in enc.items()}
            inputs = {key: torch.tensor([value], dtype=torch.long) for key, value in enc.items()}
            with torch.inference_mode():
                logits = self.model(**inputs).logits[0]
                probs = torch.softmax(logits, dim=-1).tolist()
        return {
            "probabilities": {self.labels[i]: float(p) for i, p in enumerate(probs)},
            "truncated": truncated,
            "tokens": min(full_len, self.max_tokens),
        }


_lock = threading.Lock()
# transformers resolves its symbols lazily; if two background threads import it for the
# very first time at the same moment, one of them can fail. Serialise that first import.
_import_lock = threading.Lock()
_registry: dict = {}
_cache_dir: Path = Path(__file__).resolve().parent / "model_cache"


def configure(cache_dir, specs) -> None:
    """Register model specs and the local cache folder. Existing loaded models are kept
    when the model id has not changed."""
    global _cache_dir
    _cache_dir = Path(cache_dir)
    with _lock:
        for spec in specs:
            old = _registry.get(spec.key)
            if old is None or old.spec.model_id != spec.model_id:
                _registry[spec.key] = ModelHandle(spec=spec)
            else:
                old.spec = spec


def _friendly_error(exc: Exception, spec: ModelSpec) -> str:
    if isinstance(exc, ModelLabelError):
        return str(exc)
    if isinstance(exc, ImportError):
        return ("The 'transformers' or 'torch' package is not installed. "
                "Run setup.bat again (or: pip install -r requirements.txt).")
    text = str(exc).lower()
    network_hints = ("connect", "offline", "resolve", "timed out", "timeout", "name or service",
                     "not a valid model identifier", "couldn't find", "is not a local folder",
                     "401", "403", "404", "max retries")
    if isinstance(exc, OSError) and any(h in text for h in network_hints):
        return (f"Could not download or find the model '{spec.model_id}'. Check your internet "
                "connection and the model ID, then press 'Try again'.")
    return f"The model '{spec.model_id}' failed to load ({type(exc).__name__}). See the console for details."


def _normalise_labels(id2label: dict, spec: ModelSpec) -> dict:
    labels = {int(i): str(name).strip().lower() for i, name in id2label.items()}
    if set(labels.values()) != set(spec.expected_labels):
        raise ModelLabelError(
            f"The model '{spec.model_id}' reports the labels {sorted(labels.values())}, but this app expects "
            f"{sorted(spec.expected_labels)}. Run check_models.py to see them, and do not guess a mapping."
        )
    return labels


def _load_blocking(handle: ModelHandle) -> None:
    spec = handle.spec
    try:
        log.info("Loading model %s ...", spec.model_id)
        with _import_lock:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

        cache = str(_cache_dir)
        tokenizer = AutoTokenizer.from_pretrained(spec.model_id, cache_dir=cache)
        model = AutoModelForSequenceClassification.from_pretrained(spec.model_id, cache_dir=cache)
        model.eval()
        model.to("cpu")
        labels = _normalise_labels(model.config.id2label, spec)
        caps = [MAX_TOKENS_CAP]
        tok_max = getattr(tokenizer, "model_max_length", None)
        if isinstance(tok_max, int) and 0 < tok_max < 10 ** 6:
            caps.append(tok_max)
        pos = getattr(model.config, "max_position_embeddings", None)
        if isinstance(pos, int) and pos > 2:
            caps.append(pos - 2)
        classifier = Classifier(tokenizer, model, labels, max_tokens=min(caps))
        with _lock:
            handle.classifier, handle.state, handle.message = classifier, STATE_READY, "Model is ready."
        log.info("Model %s is ready (labels: %s)", spec.model_id, sorted(labels.values()))
    except Exception as exc:  # noqa: BLE001 - we report every failure to the user
        log.exception("Model %s failed to load", spec.model_id)
        with _lock:
            handle.classifier, handle.state = None, STATE_ERROR
            handle.message = _friendly_error(exc, spec)


def ensure_loading(key: str, retry: bool = False) -> dict:
    """Start loading a model in the background (once). With retry=True an errored model is tried again."""
    with _lock:
        handle = _registry[key]
        start = handle.state == STATE_NOT_LOADED or (retry and handle.state == STATE_ERROR)
        if start:
            handle.state = STATE_LOADING
            handle.message = ("Loading the AI model. The first run downloads it, which can take a few "
                              "minutes. Later runs load from the local cache.")
            handle.thread = threading.Thread(target=_load_blocking, args=(handle,), daemon=True, name=f"load-{key}")
            handle.thread.start()
    return get_status(key)


def load_now(key: str) -> dict:
    """Blocking load (used by check_models.py). Returns the final status."""
    ensure_loading(key, retry=True)
    handle = _registry[key]
    if handle.thread is not None:
        handle.thread.join()
    return get_status(key)


def get_status(key: str) -> dict:
    with _lock:
        h = _registry[key]
        return {"key": key, "title": h.spec.title, "model_id": h.spec.model_id, "state": h.state, "message": h.message}


def get_all_status() -> dict:
    return {key: get_status(key) for key in list(_registry)}


def get_classifier(key: str) -> Classifier:
    """Return the ready classifier, or raise ModelUnavailable with a user-friendly message."""
    with _lock:
        h = _registry[key]
        state, message, clf = h.state, h.message, h.classifier
    if state == STATE_READY and clf is not None:
        return clf
    if state == STATE_NOT_LOADED:
        ensure_loading(key)
        raise ModelUnavailable("The AI model has just started loading. Please wait a moment and try again.", STATE_LOADING)
    if state == STATE_LOADING:
        raise ModelUnavailable("The AI model is still loading. Please wait until it is ready, then try again.", STATE_LOADING)
    raise ModelUnavailable(message or "The AI model is unavailable.", STATE_ERROR)


# ---- test hooks (used only by the automated tests) ----
def _inject_for_tests(key: str, classifier) -> None:
    with _lock:
        h = _registry[key]
        h.classifier, h.state, h.message = classifier, STATE_READY, "Injected test model."


def _reset_for_tests() -> None:
    with _lock:
        _registry.clear()
