"""Tests for scripts/devnest/s5_pilot_slug.py — supervised S5 pilot step."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/s5_pilot_slug.py"

spec = importlib.util.spec_from_file_location("s5_pilot_slug", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
pilot_slug = mod.pilot_slug


class TestPilotSlug(unittest.TestCase):
    """Cover the three contract guarantees: basic, punctuation/space, truncation."""

    def test_basic_conversion(self) -> None:
        """Lowercase, collapse whitespace, strip dashes."""
        result = pilot_slug("  Hello World  ")
        self.assertEqual(result, "hello-world")

    def test_punctuation_and_whitespace_collapsing(self) -> None:
        """Runs of non-alphanumeric characters become a single dash."""
        result = pilot_slug("OPS-3855:   pilot step!!! (supervised)")
        self.assertEqual(result, "ops-3855-pilot-step-supervised")

    def test_truncation_to_60_characters(self) -> None:
        """Slug longer than 60 characters is truncated."""
        long_text = "a" * 50 + "-" + "b" * 20
        result = pilot_slug(long_text)
        self.assertEqual(len(result), 60)
        self.assertEqual(result, "a" * 50 + "-" + "b" * 9)

    def test_empty_and_dash_only(self) -> None:
        """Empty or dash-only input yields empty string."""
        self.assertEqual(pilot_slug(""), "")
        self.assertEqual(pilot_slug("---"), "")
        self.assertEqual(pilot_slug("   "), "")

    def test_alphanumeric_only_preserved(self) -> None:
        """Pure alphanumeric text is just lowered (within 60 chars)."""
        result = pilot_slug("Hello123")
        self.assertEqual(result, "hello123")


if __name__ == "__main__":
    unittest.main()