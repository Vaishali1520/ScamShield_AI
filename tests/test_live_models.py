"""LIVE tests with the real models. Skipped by default (they download the models).
Run on your PC with internet:   set SCAMSHIELD_RUN_LIVE_TESTS=1   then   python -m unittest tests.test_live_models -v
They check the structure and sanity of the real outputs, not specific verdicts."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import message_detector
import model_loader
import samples
import url_detector
from config import Config
from services.validators import validate_url


@unittest.skipUnless(os.environ.get("SCAMSHIELD_RUN_LIVE_TESTS") == "1", "set SCAMSHIELD_RUN_LIVE_TESTS=1 to run")
class LiveModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model_loader._reset_for_tests()
        model_loader.configure(Config.MODEL_CACHE_DIR, [
            message_detector.make_spec(Config.MESSAGE_MODEL_ID), url_detector.make_spec(Config.URL_MODEL_ID)])
        for key in ("message", "url"):
            st = model_loader.load_now(key)
            assert st["state"] == "ready", st

    def check_probs(self, r, labels):
        self.assertEqual(set(r["probabilities"]), labels)
        self.assertAlmostEqual(sum(r["probabilities"].values()), 1.0, places=3)
        self.assertEqual(r["model_prediction"], max(r["probabilities"], key=r["probabilities"].get))
        self.assertAlmostEqual(r["confidence"], r["probabilities"][r["model_prediction"]])
        self.assertFalse(r["is_demo"])

    def test_messages(self):
        for name, text in samples.MESSAGES:
            self.check_probs(message_detector.analyze_message(text), {"fraud", "spam", "legitimate"})

    def test_long_message_is_handled(self):
        r = message_detector.analyze_message("Please verify your account now. " * 400)
        self.assertTrue(r["truncated"])

    def test_urls(self):
        for name, url in samples.URLS:
            self.check_probs(url_detector.analyze_url(url, validate_url(url, 2048)), {"legitimate", "phishing"})


if __name__ == "__main__":
    unittest.main()
