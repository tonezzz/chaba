"""No-network tests for smarter retries and hub key routing."""

import email.message
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import urllib.error

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "gemini_rest", REPO / "scripts/ada/gemini_rest.py")
gemini_rest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gemini_rest)

GEMINI_OK = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self._payload).encode()


def _http_error(code, body=b"", headers=None):
    msg = email.message.Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError(
        "http://x", code, "err", msg, io.BytesIO(body))


class PermanentCapTest(unittest.TestCase):
    def test_monthly_spending_cap_is_permanent(self):
        body = json.dumps({"error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "message": "Your project has exceeded its monthly spending cap.",
        }}).encode()
        self.assertTrue(gemini_rest._permanent_429(429, body.decode(), _http_error(429, body)))

    def test_or_free_daily_cap_is_permanent(self):
        body = b'{"error":{"message":"free-models-per-day-high-balance","metadata":{"headers":{"X-RateLimit-Remaining":"0"}}}}'
        self.assertTrue(gemini_rest._permanent_429(429, body.decode(), _http_error(429, body)))

    def test_bare_resource_exhausted_is_retryable_candidate(self):
        body = json.dumps({"error": {"status": "RESOURCE_EXHAUSTED"}}).encode()
        self.assertFalse(gemini_rest._permanent_429(429, body.decode(), _http_error(429, body)))

    def test_rate_limit_remaining_zero_header_is_permanent(self):
        exc = _http_error(429, b"{}", {"X-RateLimit-Remaining": "0"})
        self.assertTrue(gemini_rest._permanent_429(429, "{}", exc))

    def test_retry_after_is_honored(self):
        exc = _http_error(429, b"{}", {"Retry-After": "3"})
        self.assertEqual(gemini_rest._retry_after_seconds(exc, 0, base=5.0, cap=120.0), 3.0)


class GenerateRetryTest(unittest.TestCase):
    def test_permanent_429_does_not_retry(self):
        exc = _http_error(429, b'{"error":{"message":"monthly spending cap"}}')
        with patch.object(gemini_rest.urllib.request, "urlopen", side_effect=exc) as uo, \
             patch.object(gemini_rest.time, "sleep") as sleep:
            out = gemini_rest.generate("p", "gemini-3.5-flash-lite", key="k", max_attempts=4)
        self.assertIsNone(out)
        self.assertEqual(uo.call_count, 1)
        sleep.assert_not_called()

    def test_transient_429_retries_once(self):
        exc = _http_error(429, b'{"error":{"status":"RESOURCE_EXHAUSTED"}}', {"Retry-After": "0"})
        with patch.object(gemini_rest.urllib.request, "urlopen", side_effect=[exc, _Resp(GEMINI_OK)]) as uo, \
             patch.object(gemini_rest.time, "sleep"):
            out = gemini_rest.generate("p", "m", key="k", max_attempts=2)
        self.assertEqual(out, "ok")
        self.assertEqual(uo.call_count, 2)

    def test_422_budget_does_not_retry(self):
        exc = _http_error(422, b"Budget has been exceeded!")
        with patch.object(gemini_rest.urllib.request, "urlopen", side_effect=exc) as uo, \
             patch.object(gemini_rest.time, "sleep") as sleep:
            out = gemini_rest.generate("p", "m", key="k", max_attempts=4)
        self.assertIsNone(out)
        self.assertEqual(uo.call_count, 1)
        sleep.assert_not_called()


class HubRoutingTest(unittest.TestCase):
    def test_gateway_key_overrides_google_key(self):
        with patch.object(gemini_rest.urllib.request, "urlopen", return_value=_Resp(GEMINI_OK)) as uo:
            gemini_rest.generate(
                "p", "gemini-3.5-flash-lite",
                key="google-key",
                gateway_key="LITELLM_KEY_CHABA",
                base_url_override="http://100.102.134.91:4000",
                max_attempts=1)
        req = uo.call_args.args[0]
        self.assertEqual(req.get_header("X-goog-api-key"), "LITELLM_KEY_CHABA")
        self.assertEqual(req.get_header("Authorization"), "Bearer LITELLM_KEY_CHABA")
        self.assertEqual(req.full_url, "http://100.102.134.91:4000/v1beta/models/gemini-3.5-flash-lite:generateContent")

    def test_direct_google_does_not_send_authorization_bearer(self):
        with patch.object(gemini_rest.urllib.request, "urlopen", return_value=_Resp(GEMINI_OK)) as uo:
            gemini_rest.generate(
                "p", "gemini-3.5-flash-lite", key="gk",
                base_url_override=gemini_rest.DIRECT_BASE, max_attempts=1)
        req = uo.call_args.args[0]
        self.assertIsNone(req.get_header("Authorization"))

    def test_env_gateway_key_fallback(self):
        with patch.dict(gemini_rest.os.environ, {"LITELLM_KEY_CHABA": "vk"}, clear=False):
            key = gemini_rest._gateway_api_key(None, "http://100.102.134.91:4000", None)
        self.assertEqual(key, "vk")


if __name__ == "__main__":
    unittest.main()
