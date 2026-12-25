"""vi-turnover-target (OPS-3298): min-hold shadow variant (v1-minhold2).

Synthetic-rows coverage of enforce_min_hold: a name may leave the
shadow book only after holding min_hold=2 quarters; prev names that
would otherwise drop are held while they have held < min_hold AND
are still tradable.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "vi-paper.py"

spec = importlib.util.spec_from_file_location("vi_paper", SCRIPT)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)


def _rows(syms, gates=None):
    rows = []
    for i, s in enumerate(syms):
        rows.append({"sym": s, "score": float(10 - i), "gate": False,
                     "alt": {}})
    for i, s in enumerate(syms):
        if gates and s in gates:
            rows[i]["gate"] = True
    return rows


def _bars(syms):
    return {s: {"bars": [[1] * 7, [2] + [1] * 6]} for s in syms}


class TestMinHold(unittest.TestCase):
    def test_registered_variant(self):
        v = next(v for v in vp.SHADOW_VARIANTS
                 if v["id"] == "v1-minhold2")
        self.assertEqual(v["scorer"], "v1")
        self.assertEqual(v["min_hold"], 2)

    def test_prev_names_held_until_two_quarters(self):
        syms = ["A", "B", "C", "D"]
        rows = _rows(syms)
        bars = _bars(syms)
        ledger = {"shadow": {"v1-minhold2": {
            "names": ["A", "B"], "hold_counts": {"A": 1, "B": 1}}}}
        v = next(v for v in vp.SHADOW_VARIANTS
                 if v["id"] == "v1-minhold2")
        # current selection drops A,B; they have held only 1 < 2
        # quarters -> both stay held
        out = vp.enforce_min_hold(v, ledger, "v1-minhold2",
                                  ["C", "D"], rows, bars)
        self.assertEqual(out, ["C", "D", "A", "B"])
        self.assertEqual(ledger["shadow"]["v1-minhold2"]["hold_counts"],
                         {"A": 2, "B": 2, "C": 1, "D": 1})

    def test_names_past_floor_leave(self):
        syms = ["A", "B", "C", "D"]
        rows = _rows(syms)
        bars = _bars(syms)
        ledger = {"shadow": {"v1-minhold2": {
            "names": ["A", "B"], "hold_counts": {"A": 2, "B": 2}}}}
        v = next(v for v in vp.SHADOW_VARIANTS
                 if v["id"] == "v1-minhold2")
        out = vp.enforce_min_hold(v, ledger, "v1-minhold2",
                                  ["C", "D"], rows, bars)
        self.assertEqual(out, ["C", "D"])

    def test_under_floor_names_held_even_if_not_selected(self):
        syms = ["A", "B", "C"]
        rows = _rows(syms)
        bars = _bars(syms)
        ledger = {"shadow": {"v1-minhold2": {
            "names": ["A", "B"], "hold_counts": {"A": 1, "B": 1}}}}
        v = next(v for v in vp.SHADOW_VARIANTS
                 if v["id"] == "v1-minhold2")
        out = vp.enforce_min_hold(v, ledger, "v1-minhold2",
                                  ["C"], rows, bars)
        self.assertEqual(out, ["C", "A", "B"])

    def test_nontradable_prev_name_dropped(self):
        syms = ["A", "B", "C"]
        rows = _rows(syms)
        bars = _bars(syms)          # all tradable
        bars.pop("B")               # B has no bars -> not tradable
        ledger = {"shadow": {"v1-minhold2": {
            "names": ["A", "B"], "hold_counts": {"A": 1, "B": 1}}}}
        v = next(v for v in vp.SHADOW_VARIANTS
                 if v["id"] == "v1-minhold2")
        out = vp.enforce_min_hold(v, ledger, "v1-minhold2",
                                  ["C"], rows, bars)
        self.assertEqual(out, ["C", "A"])


class TestShadowVariantRegistration(unittest.TestCase):
    def test_scorer_string_variants_registered(self):
        ids = {v["id"] for v in vp.SHADOW_VARIANTS}
        self.assertIn("dividend-owner", ids)
        self.assertIn("v1-no-quality", ids)
        v = next(v for v in vp.SHADOW_VARIANTS if v["id"] == "dividend-owner")
        self.assertEqual(v["scorer"], "dividend-owner")
        v2 = next(v for v in vp.SHADOW_VARIANTS if v["id"] == "v1-no-quality")
        self.assertEqual(v2["scorer"], "v1-no-quality")


if __name__ == "__main__":
    unittest.main()
