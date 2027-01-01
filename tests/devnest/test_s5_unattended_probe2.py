"""Tests for scripts/devnest/s5_unattended_probe2.py."""

import unittest

from scripts.devnest.s5_unattended_probe2 import probe2_normalize


class TestProbe2Normalize(unittest.TestCase):
    """At least three cases: basic lowercasing, whitespace collapsing,
    and empty / whitespace-only input."""

    def test_basic_lowercasing(self) -> None:
        """Case is lowered and surrounding whitespace is stripped."""
        result = probe2_normalize("  Hello World  ")
        self.assertEqual(result, "hello world")

    def test_whitespace_collapsing(self) -> None:
        """Internal runs of whitespace are collapsed to a single space."""
        result = probe2_normalize("foo\t  bar\n\nbaz")
        self.assertEqual(result, "foo bar baz")

    def test_empty_and_whitespace_only(self) -> None:
        """Empty string and whitespace-only input both produce ''."""
        self.assertEqual(probe2_normalize(""), "")
        self.assertEqual(probe2_normalize("   "), "")
        self.assertEqual(probe2_normalize("\t\n  \t"), "")

    def test_already_normalized(self) -> None:
        """Already normalised text is unchanged."""
        result = probe2_normalize("hello world")
        self.assertEqual(result, "hello world")

    def test_mixed_case(self) -> None:
        """Mixed-case input is fully lowered."""
        result = probe2_normalize("  Quick Brown Fox  ")
        self.assertEqual(result, "quick brown fox")


if __name__ == "__main__":
    unittest.main()