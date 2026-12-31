"""Static LiteLLM/Ollama catalog conformance (OPS-3744 hardening)."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/ollama-catalog-check.py"


class CatalogCheck(unittest.TestCase):
    def test_static_litellm_legs_resolve_cleanly(self):
        r = subprocess.run(
            ["python3", str(SCRIPT)], cwd=REPO,
            capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OLLAMA-CATALOG verdict=clean", r.stdout)
        self.assertIn("dangling=0", r.stdout)


if __name__ == "__main__":
    unittest.main()
