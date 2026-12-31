"""vi-paper sector_exclude shadow variant (card
vi-paper-sector-exclude-shadow-variant-v-fe9ce5).

Synthetic-rows coverage of the 'sector_exclude' option: excluded-sector
picks dropped, unknown/missing sector KEPT (never exclude on missing
data), rule-string/notes, ordering vs sector_cap/top_n, and the
live_select fast-path guard (a promoted sector_exclude variant must NOT
take the v1 default path). No network.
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

EXCL = ["Consumer Cyclical", "Real Estate"]


def _variant(vid):
    return next(v for v in vp.SHADOW_VARIANTS if v["id"] == vid)


def _rows_gated(n=8):
    """n gated v1 rows, score descending with sym index."""
    return [{"sym": f"S{i:02d}", "score": 90.0 - i,
             "gate": True, "price": 10.0, "iv": 20.0,
             "mos_ratio_actual": 0.5, "alt": {}}
            for i in range(n)]


def _bars(syms):
    return {s: {"bars": [[1, 1, 1, 1, 1, 1, 1.0],
                         [2, 1, 1, 1, 1, 1, 1.0]]}
            for s in syms}


def _sectors():
    return {"S00": "Consumer Cyclical", "S01": "Real Estate",
            "S02": "Consumer Cyclical", "S03": "Financial Services",
            "S04": "Industrials", "S05": None,
            # S06, S07 absent -> also unknown
            }


class TestSectorExclude(unittest.TestCase):
    def test_variant_registered(self):
        v = _variant("v1-exccre")
        self.assertEqual(v["scorer"], "v1")
        self.assertEqual(v["sector_exclude"], EXCL)
        self.assertIsNone(v.get("sector_cap"))
        self.assertIsNone(v.get("top_n"))
        self.assertIsNone(v.get("projection"))

    def test_exclude_drops_known_keeps_unknown(self):
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        rule, sel, notes = vp.shadow_select(
            _variant("v1-exccre"), rows, bars, _sectors())
        self.assertEqual(rule, "gate+sector-excl")
        syms = [r["sym"] for r in sel]
        # S00/S01/S02 excluded by sector; S05 None-sector and S06/S07
        # missing-sector all KEPT
        self.assertEqual(syms, ["S03", "S04", "S05", "S06", "S07"])
        self.assertTrue(any("sector exclude" in n for n in notes))
        self.assertTrue(any("S00" in n and "S02" in n for n in notes))

    def test_no_exclude_variant_untouched(self):
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        v = dict(_variant("v1-exccre"))
        v.pop("sector_exclude")
        rule, sel, _ = vp.shadow_select(v, rows, bars, _sectors())
        self.assertEqual(rule, "gate")
        self.assertEqual(len(sel), 8)

    def test_empty_sectors_map_keeps_everything(self):
        # sectors never fetched / all-unknown -> exclude is a no-op,
        # never drops on missing data
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        rule, sel, notes = vp.shadow_select(
            _variant("v1-exccre"), rows, bars, {})
        self.assertEqual(rule, "gate+sector-excl")
        self.assertEqual(len(sel), 8)
        self.assertFalse(any("dropped" in n for n in notes))

    def test_exclude_runs_before_top_n(self):
        # top_n must trim the post-exclusion book, not pre-exclusion
        v = dict(_variant("v1-exccre"))
        v["top_n"] = 3
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        rule, sel, _ = vp.shadow_select(v, rows, bars, _sectors())
        self.assertEqual(rule, "gate+sector-excl+top3")
        self.assertEqual([r["sym"] for r in sel],
                         ["S03", "S04", "S05"])

    def test_exclude_runs_before_sector_cap(self):
        # cap counts only the post-exclusion book: 3 kept Financial
        # Services would exceed cap2 only if cap ran first on raw sel
        v = dict(_variant("v1-exccre"))
        v["sector_cap"] = 2
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        sectors = _sectors()
        sectors.update({"S05": "Financial Services",
                        "S06": "Financial Services",
                        "S07": "Financial Services"})
        rule, sel, _ = vp.shadow_select(v, rows, bars, sectors)
        self.assertEqual(rule, "gate+sector-excl+sector-cap2")
        syms = [r["sym"] for r in sel]
        # post-exclusion book: S03,S04(Fin? no—S04 Industrials)
        # kept = S03 FS, S04 Ind, S05 FS, S06 FS, S07 FS -> cap2 keeps
        # first two FS (S03,S05), drops S06,S07; S04 always kept
        self.assertEqual(syms, ["S03", "S04", "S05"])

    def test_promoted_exccre_skips_v1_fast_path(self):
        # live_select must route sector_exclude variants through
        # shadow_select — the v1 fast-path would silently drop the
        # exclusion.
        spec_live = vp.live_selector_spec(
            {"live_selector": "v1-exccre"})
        self.assertEqual(spec_live.get("sector_exclude"), EXCL)
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        rule, sel, _ = vp.live_select(spec_live, rows, bars,
                                      _sectors())
        self.assertEqual(rule, "gate+sector-excl")
        self.assertEqual(len(sel), 5)
        self.assertEqual(sel[0]["sym"], "S03")

    def test_default_v1_selector_unchanged(self):
        rows = _rows_gated(8)
        bars = _bars(r["sym"] for r in rows)
        rule, sel, _ = vp.live_select(vp.live_selector_spec({}),
                                      rows, bars, _sectors())
        self.assertEqual(rule, "gate")
        self.assertEqual(len(sel), 8)


if __name__ == "__main__":
    unittest.main()
