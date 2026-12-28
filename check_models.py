"""Check that both AI models download, load and give real predictions on your PC.

Run from the project folder (virtual environment active):   python check_models.py
The first run downloads the models (needs internet) into the model_cache folder.
It prints the models' REAL outputs for harmless sample data. Nothing is faked or hard-coded.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests"))

import message_detector
import model_loader
import samples
import url_detector
from config import Config
from services.validators import ValidationError, validate_url


def main() -> int:
    model_loader.configure(Config.MODEL_CACHE_DIR, [
        message_detector.make_spec(Config.MESSAGE_MODEL_ID), url_detector.make_spec(Config.URL_MODEL_ID)])
    failed = False
    for key in ("message", "url"):
        print(f"\nLoading {key} model ... (first run downloads it)")
        status = model_loader.load_now(key)
        print(f"  model : {status['model_id']}\n  state : {status['state']}\n  info  : {status['message']}")
        if status["state"] != "ready":
            failed = True
            continue
        clf = model_loader.get_classifier(key)
        print(f"  labels: {sorted(clf.labels.values())}   (max tokens: {clf.max_tokens})")

    if model_loader.get_status("message")["state"] == "ready":
        print("\n=== MESSAGE MODEL: real predictions ===")
        for name, text in samples.MESSAGES:
            r = message_detector.analyze_message(text)
            probs = ", ".join(f"{k}={v:.3f}" for k, v in r["probabilities"].items())
            print(f"- {name:32s} -> {r['model_prediction']:10s} ({r['label']}), confidence {r['confidence']*100:5.1f}%   [{probs}]")

    if model_loader.get_status("url")["state"] == "ready":
        print("\n=== URL MODEL: real predictions ===")
        for name, url in samples.URLS:
            r = url_detector.analyze_url(url, validate_url(url, 2048))
            probs = ", ".join(f"{k}={v:.3f}" for k, v in r["probabilities"].items())
            print(f"- {name:24s} {url[:55]:55s} -> {r['model_prediction']:10s} ({r['label']}), confidence {r['confidence']*100:5.1f}%   [{probs}]")
        print("\n=== Invalid URL input (rejected before the model is used) ===")
        for bad in samples.INVALID_URLS:
            try:
                validate_url(bad, 2048)
                print(f"- {bad!r}: UNEXPECTEDLY ACCEPTED")
                failed = True
            except ValidationError as e:
                print(f"- {bad!r}: rejected - {e}")

    print("\nRESULT:", "some checks FAILED (see messages above)" if failed else "all models loaded and ran OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
