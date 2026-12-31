"""Pilot slug generator for the supervised S5 branch-pilot step.

OPS-3855 pilot step: convert arbitrary text into a URL/filename-safe
slug: lowercase, reduce every run of non-alphanumeric chars to a single
dash, strip leading/trailing dashes, truncate to 60 chars.
"""

from __future__ import annotations

import re

__all__ = ["pilot_slug"]

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def pilot_slug(text: str) -> str:
    """Return a 60‑char max slug for *text*.

    * Lowers case.
    * Collapses every run of non‑alphanumeric characters to a single ``-``.
    * Strips leading / trailing dashes.
    * Truncates to 60 characters.
    """
    lowered = text.lower()
    collapsed = _NON_ALNUM_RE.sub("-", lowered)
    stripped = collapsed.strip("-")
    return stripped[:60]