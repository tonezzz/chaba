"""Regression tests for scripts/lessons-audit.py:audit_one body_len.

The markup strip must remove real HTML tags/comments without eating
comparison/math angle brackets (EBITDA<3, <200w SMA) — the naive
<[^>]+> pattern false-positived on those and under-measured body_chars
(card lesson-audit-bodylen-tagstrip-noise).
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location(
    "lessons_audit", REPO / "scripts" / "lessons-audit.py")
la = importlib.util.module_from_spec(spec)
sys.modules["lessons_audit"] = la
spec.loader.exec_module(la)

FUTURE = "2999-01-01"


def body_len(content: str) -> int:
    return la.audit_one("lesson-x", "t", "intro", FUTURE,
                        content)["body_chars"]


class TagStrip(unittest.TestCase):
    def test_real_tags_still_stripped(self):
        html = '<h3>Title</h3><p>body <strong>bold</strong> ' \
               '<a href="https://x">link</a></p>'
        self.assertEqual(body_len(html), len("Titlebody bold link"))

    def test_attributes_and_multiline_tags_stripped(self):
        html = '<div class="a" data-x="1">\ntext\n</div>'
        self.assertEqual(body_len(html), len("text"))

    def test_comments_stripped(self):
        self.assertEqual(body_len("a<!-- hidden note -->b"), 2)

    def test_math_comparisons_not_eaten(self):
        # <200w SMA ...> previously matched <[^>]+> up to a far '>' and
        # swallowed kilobytes of real content.
        content = ("rules: close <200w SMA; EBITDA<3 is a fail; "
                   "RSI <30 oversold, >70 overbought. " + "x" * 400)
        want = len("rules: close <200w SMA; EBITDA<3 is a fail; "
                   "RSI <30 oversold, >70 overbought. " + "x" * 400)
        self.assertEqual(body_len(content), want)

    def test_jsx_component_names_count_as_content(self):
        # panelui/media lessons teach with JSX — <Alert.Title> is not
        # an HTML tag and must not be stripped.
        content = "<Alert.Title>Hi</Alert.Title>" + "y" * 100
        self.assertEqual(body_len(content),
                         len("<Alert.Title>Hi</Alert.Title>") + 100)

    def test_thin_flag_boundary(self):
        r = la.audit_one("lesson-x", "t", "intro", FUTURE,
                         "<p>tiny</p>")
        self.assertIn("R2:thin(4ch)", r["flags"])
        ok = la.audit_one("lesson-x", "t", "intro", FUTURE,
                          "<p>" + "word " * 200 + "</p>")
        self.assertFalse(any(f.startswith("R2:") for f in ok["flags"]))


if __name__ == "__main__":
    unittest.main()
