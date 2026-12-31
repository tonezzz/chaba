"""Tests for litellm_chat.gateway() credential resolution — the
DEFAULT_ENV_FILES chain added for card litellm-chat-local-key-acl-gap:
the mddb-gemini virtual key is ACL'd off chat-local (403
key_model_access_denied), so the chaba key must win when both files
exist, with mddb-gemini as fallback."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO = Path(__file__).resolve().parents[2]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


litellm_chat = _load("litellm_chat", "scripts/ada/litellm_chat.py")


class GatewayEnvChainTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        d = Path(self._td.name)
        self.chaba = d / "litellm-chaba.env"
        self.gemini = d / "mddb-gemini.env"
        self.chaba.write_text(
            "LITELLM_URL=http://chaba:4000/v1\nLITELLM_KEY=CHABAKEY\n")
        self.gemini.write_text(
            "LITELLM_URL=http://gemini:4000/v1\nLITELLM_KEY=GEMKEY\n"
            "OTHER=x\n")
        self._saved = litellm_chat.DEFAULT_ENV_FILES
        litellm_chat.DEFAULT_ENV_FILES = (str(self.chaba),
                                          str(self.gemini))
        self.addCleanup(setattr, litellm_chat, "DEFAULT_ENV_FILES",
                        self._saved)
        for var in ("LITELLM_URL", "LITELLM_KEY", "LITELLM_ENV_FILE"):
            self.addCleanup(os.environ.pop, var, None)
            os.environ.pop(var, None)

    def test_chaba_key_wins_when_both_files_exist(self):
        self.assertEqual(
            litellm_chat.gateway(),
            ("http://chaba:4000/v1", "CHABAKEY"))

    def test_gemini_file_is_fallback(self):
        self.chaba.unlink()
        self.assertEqual(
            litellm_chat.gateway(),
            ("http://gemini:4000/v1", "GEMKEY"))

    def test_explicit_env_file_stays_single_file(self):
        explicit = Path(self._td.name) / "explicit.env"
        explicit.write_text("LITELLM_URL=http://explicit:1/v1\n"
                            "LITELLM_KEY=EXP\n")
        self.assertEqual(
            litellm_chat.gateway(env_file=str(explicit)),
            ("http://explicit:1/v1", "EXP"))
        os.environ["LITELLM_ENV_FILE"] = str(explicit)
        self.assertEqual(
            litellm_chat.gateway(),
            ("http://explicit:1/v1", "EXP"))

    def test_process_env_still_wins_over_files(self):
        os.environ["LITELLM_URL"] = "http://env:9/v1"
        os.environ["LITELLM_KEY"] = "ENVK"
        self.assertEqual(
            litellm_chat.gateway(),
            ("http://env:9/v1", "ENVK"))


if __name__ == "__main__":
    unittest.main()
