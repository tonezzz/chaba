"""vi-paper rank-semantics shadow variants (card
vi-paper-rank-shadow-variant / OPS-2566).

Synthetic-rows coverage of the 'pct' projection: within-universe
percentile scoring, top-quintile gate, top_n trim, tie mid-rank, and
the live_select fast-path guard (a promoted pct variant must NOT take
the v1 default path). No network.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "vi" / "vi-paper.py"

spec = importlib.util.spec_from_file_location("vi_paper", SCRIPT)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)


def _rows(n=80):
    return [{"sym": f"S{i:02d}", "score": float(i), "gate": False,
             "alt": {}} for i in range(n)]


def _bars(n=80):
    return {f"S{i:02d}": {"bars": [[1, 1, 1, 1, 1, 1, 1.0],
                                   [2, 1, 1, 1, 1, 1, 1.0]]}
            for i in range(n)}


def _variant(vid):
    return next(v for v in vp.SHADOW_VARIANTS if v["id"] == vid)


class TestPctProjection(unittest.TestCase):
    def test_registered_variants(self):
        for vid in ("v1-rank-q", "v1-rank-top6"):
            v = _variant(vid)
            self.assertEqual(v["scorer"], "v1")
            self.assertEqual(v["projection"], "pct")
            self.assertEqual(v["pct_gate"], 80.0)
        self.assertIsNone(_variant("v1-rank-q").get("top_n"))
        self.assertEqual(_variant("v1-rank-top6")["top_n"], 6)

    def test_percentile_values_and_gate(self):
        rows = _rows(80)
        view = vp.variant_view(_variant("v1-rank-q"), rows)
        by_sym = {r["sym"]: r for r in view}
        # top name: below=79 -> 100*(79+0.5)/80 = 99.38
        self.assertEqual(by_sym["S79"]["score"], 99.38)
        self.assertTrue(by_sym["S79"]["gate"])
        self.assertFalse(by_sym["S63"]["gate"])   # pct 79.38 < 80
        self.assertEqual(by_sym["S00"]["score"], 0.62)
        # monotonic in the scorer output
        scores = [by_sym[f"S{i:02d}"]["score"] for i in range(80)]
        self.assertEqual(scores, sorted(scores))

    def test_ties_get_mid_rank(self):
        rows = [{"sym": "A", "score": 50.0, "gate": False, "alt": {}},
                {"sym": "B", "score": 50.0, "gate": False, "alt": {}},
                {"sym": "C", "score": 90.0, "gate": False, "alt": {}},
                {"sym": "D", "score": 10.0, "gate": False, "alt": {}}]
        view = vp.variant_view(_variant("v1-rank-q"), rows)
        by_sym = {r["sym"]: r for r in view}
        self.assertEqual(by_sym["A"]["score"], 50.0)
        self.assertEqual(by_sym["B"]["score"], 50.0)
        self.assertEqual(by_sym["C"]["score"], 87.5)
        self.assertTrue(by_sym["C"]["gate"])
        self.assertFalse(by_sym["A"]["gate"])

    def test_selection_top_quintile_and_top6(self):
        rows, bars = _rows(), _bars()
        rule, sel, _ = vp.shadow_select(_variant("v1-rank-q"),
                                        rows, bars, {})
        self.assertEqual(rule, "gate")
        self.assertEqual(len(sel), 16)          # top quintile of 80
        self.assertEqual(sel[0]["sym"], "S79")
        self.assertEqual(sel[-1]["sym"], "S64")

        rule6, sel6, notes6 = vp.shadow_select(
            _variant("v1-rank-top6"), rows, bars, {})
        self.assertEqual(rule6, "gate+top6")
        self.assertEqual(len(sel6), 6)
        self.assertEqual([r["sym"] for r in sel6],
                         ["S79", "S78", "S77", "S76", "S75", "S74"])
        self.assertTrue(any("top-6" in n for n in notes6))

    def test_small_universe_falls_back_to_quintile(self):
        # <5 gated -> stock top-quintile fallback still rank-based
        rows = [{"sym": f"S{i}", "score": float(i), "gate": False,
                 "alt": {}} for i in range(10)]
        bars = {f"S{i}": {"bars": [[1, 1, 1, 1, 1, 1, 1.0],
                                   [2, 1, 1, 1, 1, 1, 1.0]]}
                for i in range(10)}
        rule, sel, notes = vp.shadow_select(
            _variant("v1-rank-q"), rows, bars, {})
        self.assertEqual(rule, "top-quintile")
        self.assertEqual(len(sel), 3)           # max(3, ceil(.2*10))
        self.assertEqual(sel[0]["sym"], "S9")

    def test_promoted_pct_variant_skips_v1_fast_path(self):
        # live_select must route pct variants through shadow_select —
        # the v1 fast-path would silently drop the projection.
        spec_live = vp.live_selector_spec(
            {"live_selector": "v1-rank-q"})
        self.assertEqual(spec_live.get("projection"), "pct")
        rule, sel, _ = vp.live_select(spec_live, _rows(), _bars(), {})
        self.assertEqual(rule, "gate")
        self.assertEqual(len(sel), 16)
        self.assertEqual(sel[0]["sym"], "S79")

    def test_default_v1_selector_unchanged(self):
        # regression: the plain v1 spec still takes the original path
        rule, sel, _ = vp.live_select(vp.live_selector_spec({}),
                                      _rows(), _bars(), {})
        self.assertIn(rule, ("gate", "top-quintile"))


if __name__ == "__main__":
    unittest.main()
