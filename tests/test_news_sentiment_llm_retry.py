"""score_with_llm key-iteration tests (OPS-3066 / card
lab-news-sentiment-score-with-llm-fails-3c461b).

Two defects fixed 2026-12-23 in news_sentiment.py:

1. A single transport timeout on the first key aborted the whole
   attempt (`break`) even though llm_keys() returns 3-4 keys — a
   per-key timeout can be key/model-specific, not gateway-wide.
   Timeout/URLError-class failures now `continue` to the next key,
   bounded at LLM_MAX_TIMEOUTS so a truly jammed gateway still fails
   fast to the lexicon fallback.
2. The NEWS_SENTIMENT_LLM_MODEL default was `summary` — resolves to
   qwen3:14b@tony-omen, a reasoning lane that timed out at
   LLM_TIMEOUT=120s on the real 30-headline prompt (verified twice
   2026-12-22). Default is now `gemini-2.5-flash-lite`.

No network: load_env/llm_keys/_chat_once are mocked.
"""

from __future__ import annotations

import importlib.util
import io
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "experiments" / "gold-thb-usd-causality" / "news_sentiment.py"

spec = importlib.util.spec_from_file_location("news_sentiment", SCRIPT)
ns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ns)

HEADLINES = [{"title": "gold rally continues", "source": "A",
              "pub": "2026-12-22T01:00:00+00:00", "lang": "en"}]
CFG = {"llm_desc": "gold", "llm_dir": "up",
       "llm_factors": "safe-haven flows"}


def _http_error(code):
    return urllib.error.HTTPError(
        "http://gw.test/v1/chat/completions", code, "err", {},
        io.BytesIO(b""))


class ScoreWithLlmRetryTest(unittest.TestCase):
    def _score(self, keys, chat_side_effect, env=None):
        env = {"GEMINI_BASE_URL": "http://gw.test",
               **(env or {})}
        with patch.object(ns, "load_env", return_value=env), \
             patch.object(ns, "llm_keys", return_value=keys), \
             patch.object(ns, "_chat_once",
                          side_effect=chat_side_effect) as m:
            try:
                result = ns.score_with_llm(CFG, HEADLINES)
            except Exception as e:
                result = e
        return result, m

    def test_timeout_on_first_key_falls_through_to_next(self):
        calls = []

        def fake(base, key, model, prompt):
            calls.append(key)
            if key == "k1":
                raise TimeoutError("timed out")
            return [1]

        result, m = self._score(["k1", "k2", "k3"], fake)
        self.assertEqual(result, [1])
        self.assertEqual(calls, ["k1", "k2"])

    def test_urlerror_on_first_key_falls_through(self):
        def fake(base, key, model, prompt):
            if key == "k1":
                raise urllib.error.URLError("conn reset")
            return [-1]

        result, m = self._score(["k1", "k2"], fake)
        self.assertEqual(result, [-1])

    def test_timeouts_bounded_at_llm_max(self):
        # 4 keys, every call times out — must stop after
        # LLM_MAX_TIMEOUTS transport failures, not burn all keys.
        def fake(base, key, model, prompt):
            raise TimeoutError("timed out")

        result, m = self._score(["k1", "k2", "k3", "k4"], fake)
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual(m.call_count, ns.LLM_MAX_TIMEOUTS)
        self.assertIn("timed out", str(result))

    def test_timeout_bound_counts_across_mixed_keys(self):
        # k1 timeout, k2 401 (auth skip, not a timeout), k3 timeout,
        # k4 would succeed — bound hit on k3, k4 never tried.
        def fake(base, key, model, prompt):
            if key == "k2":
                raise _http_error(401)
            if key == "k4":
                return [1]
            raise TimeoutError("timed out")

        result, m = self._score(["k1", "k2", "k3", "k4"], fake)
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual(m.call_count, 3)

    def test_parse_error_breaks_fast(self):
        # unparseable reply is model+prompt-determined — same for
        # every key, so fail fast rather than burning all keys.
        def fake(base, key, model, prompt):
            raise RuntimeError("unparseable reply")

        result, m = self._score(["k1", "k2", "k3"], fake)
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual(m.call_count, 1)

    def test_http_401_continues_unbounded_by_timeout_count(self):
        def fake(base, key, model, prompt):
            if key == "k3":
                return [0]
            raise _http_error(401)

        result, m = self._score(["k1", "k2", "k3", "k4"], fake)
        self.assertEqual(result, [0])
        self.assertEqual(m.call_count, 3)

    def test_http_500_raises_immediately(self):
        def fake(base, key, model, prompt):
            raise _http_error(500)

        result, m = self._score(["k1", "k2"], fake)
        self.assertIsInstance(result, urllib.error.HTTPError)
        self.assertEqual(result.code, 500)
        self.assertEqual(m.call_count, 1)

    def test_default_model_is_flash_lite(self):
        captured = {}

        def fake(base, key, model, prompt):
            captured["model"] = model
            return [1]

        result, m = self._score(["k1"], fake)
        self.assertEqual(result, [1])
        self.assertEqual(captured["model"], "gemini-2.5-flash-lite")

    def test_env_model_override_wins(self):
        captured = {}

        def fake(base, key, model, prompt):
            captured["model"] = model
            return [1]

        result, m = self._score(
            ["k1"], fake,
            env={"NEWS_SENTIMENT_LLM_MODEL": "gemini-3.5-flash-lite"})
        self.assertEqual(result, [1])
        self.assertEqual(captured["model"], "gemini-3.5-flash-lite")

    def test_missing_base_url_falls_back_to_gateway_default(self):
        # No GEMINI_BASE_URL but keys exist -> GATEWAY_DEFAULT_BASE.
        captured = {}

        def fake(base, key, model, prompt):
            captured["base"] = base
            return [1]

        env = {"NEWS_SENTIMENT_LLM_MODEL": "x"}  # no GEMINI_BASE_URL
        with patch.object(ns, "load_env", return_value=env), \
             patch.object(ns, "llm_keys", return_value=["k1"]), \
             patch.object(ns, "_chat_once", side_effect=fake):
            result = ns.score_with_llm(CFG, HEADLINES)
        self.assertEqual(result, [1])
        self.assertEqual(captured["base"], ns.GATEWAY_DEFAULT_BASE)

    def test_no_keys_raises_before_any_call(self):
        env = {"GEMINI_BASE_URL": "http://gw.test"}
        with patch.object(ns, "load_env", return_value=env), \
             patch.object(ns, "llm_keys", return_value=[]), \
             patch.object(ns, "_chat_once") as m:
            with self.assertRaises(RuntimeError):
                ns.score_with_llm(CFG, HEADLINES)
        m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
