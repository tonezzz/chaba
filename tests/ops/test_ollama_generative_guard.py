"""ollama-generative-guard behavior tests (OPS-3744)."""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/ollama-generative-guard.py"
spec = importlib.util.spec_from_file_location("ollama_generative_guard", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["ollama_generative_guard"] = mod
spec.loader.exec_module(mod)


def run_guard(argv, resident, unload_side_effect=None):
    """Run main() with API seams mocked; return (rc, unloaded, stdout)."""
    unloaded = []

    def fake_unload(_base, model, timeout=10.0):
        unloaded.append(model)
        if unload_side_effect:
            unload_side_effect(model)

    out = io.StringIO()
    with tempfile.TemporaryDirectory() as td, \
            mock.patch.object(sys, "argv", ["guard", "--report-dir", td] + argv), \
            mock.patch.object(mod, "resident_models", side_effect=resident), \
            mock.patch.object(mod, "unload_model", side_effect=fake_unload), \
            mock.patch("sys.stdout", out):
        try:
            rc = mod.main()
        except SystemExit as e:  # argparse only; normal main returns int
            rc = int(e.code or 0)
    return rc, unloaded, out.getvalue()


class Guard(unittest.TestCase):
    def test_norm_model_adds_latest_and_compares_case_insensitively(self):
        self.assertEqual(mod.norm_model("BGE-M3"), "bge-m3:latest")
        self.assertEqual(mod.norm_model("nomic-embed-text:latest"),
                         "nomic-embed-text:latest")

    def test_embedding_residents_are_allowed(self):
        rc, unloaded, _out = run_guard([], [[
            "bge-m3:latest", "nomic-embed-text:latest"]])
        self.assertEqual(rc, 0)
        self.assertEqual(unloaded, [])

    def test_generative_resident_is_unloaded(self):
        rc, unloaded, _out = run_guard([], [[
            "bge-m3:latest", "llama3.2:3b"], ["bge-m3:latest"]])
        self.assertEqual(rc, 0)
        self.assertEqual(unloaded, ["llama3.2:3b"])

    def test_moondream_without_tag_is_still_a_violation(self):
        rc, unloaded, _out = run_guard([], [["moondream"], []])
        self.assertEqual(rc, 0)
        self.assertEqual(unloaded, ["moondream"])

    def test_api_error_is_a_failure(self):
        err = urllib.error.URLError("refused")
        rc, unloaded, _out = run_guard([], [err])
        self.assertEqual(rc, 1)
        self.assertEqual(unloaded, [])

    def test_dry_run_reports_would_unload_without_calling_unload(self):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["guard", "--dry-run"]), \
                mock.patch.object(mod, "resident_models", return_value=["llama3.2:3b"]), \
                mock.patch.object(mod, "unload_model") as unload, \
                mock.patch("sys.stdout", out):
            rc = mod.main()
        self.assertEqual(rc, 0)
        unload.assert_not_called()
        self.assertIn('"would_unload"', out.getvalue())


if __name__ == "__main__":
    unittest.main()
