"""Validation probe 2 for the unattended flip (Tony directive 2027-01-01).

Provides ``probe2_normalize`` which strips leading/trailing whitespace,
collapses every internal run of whitespace to a single space, and
lowercases the result.
"""

from __future__ import annotations

import re

__all__ = ["probe2_normalize"]

_COLLAPSE_WS_RE = re.compile(r"\s+")


def probe2_normalize(text: str) -> str:
    """Normalise *text* for comparison.

    * Strips leading and trailing whitespace.
    * Collapses every internal run of whitespace characters to a single space.
    * Lowercases the result.
    """
    stripped = text.strip()
    collapsed = _COLLAPSE_WS_RE.sub(" ", stripped)
    return collapsed.lower()