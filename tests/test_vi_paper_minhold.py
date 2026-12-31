"""Unit tests for vi-paper.py min_hold_q shadow variant (vi-turnover-target).

Covers:
  1. v1-minhold2q is registered in SHADOW_VARIANTS with scorer='v1', min_hold_q=2.
  2. Incumbent with quarters_held < 2 that still passes gate is retained.
  3. Incumbent with quarters_held < 2 that fails gate is dropped.
  4. Incumbent with quarters_held >= 2 follows normal rebalance (not force-retained).
  5. update_shadow tracks quarters_held increments and resets on drop/re-entry.
  6. Live select_portfolio is completely untouched by min_hold_q logic.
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


def _bars(price: float = 10.0) -> dict:
    # Yahoo 7-tuple: [time, open, high, low, close, volume, adjclose]
    return {
        "bars": [
            [1700000000, price, price, price, price, 1000, price],
            [1700086400, price, price, price, price, 1000, price],
        ]
    }


class TestViPaperMinHold(unittest.TestCase):
    def test_variant_registered(self) -> None:
        v = next((x for x in vp.SHADOW_VARIANTS if x["id"] == "v1-minhold2q"), None)
        self.assertIsNotNone(v)
        self.assertEqual(v["scorer"], "v1")
        self.assertIsNone(v["sector_cap"])
        self.assertEqual(v["min_hold_q"], 2)

    def test_retains_gate_passing_incumbent_under_min_hold(self) -> None:
        # Force top-quintile widening (<5 gate passers) or top_n so AAA would
        # normally drop out of sel despite still passing gate.
        rows = [
            {"sym": "A", "score": 90.0, "gate": True},
            {"sym": "B", "score": 88.0, "gate": True},
            {"sym": "C", "score": 85.0, "gate": True},
            {"sym": "D", "score": 70.0, "gate": True},  # incumbent q=1, still passes gate
            {"sym": "E", "score": 65.0, "gate": False}, # incumbent q=1, fails gate -> drop
            {"sym": "F", "score": 68.0, "gate": True},  # incumbent q=2, eligible for normal drop
        ]
        bars_map = {r["sym"]: _bars() for r in rows}
        variant = {"id": "test-mh", "scorer": "v1", "sector_cap": None, "top_n": 3, "min_hold_q": 2}
        prev_held = {"D": 1, "E": 1, "F": 2}

        rule, sel, notes = vp.shadow_select(variant, rows, bars_map, {}, prev_held=prev_held)
        syms = [r["sym"] for r in sel]
        self.assertIn("minhold2q", rule)
        self.assertEqual(sorted(syms), ["A", "B", "C", "D"])
        self.assertNotIn("E", syms)  # failed gate -> dropped
        self.assertNotIn("F", syms)  # held >= 2q -> normal rebalance drop
        self.assertTrue(any("D(q=1)" in n for n in notes))

        # Live select_portfolio is unaffected and returns all gate-passers
        live_rule, live_sel, _ = vp.select_portfolio(rows, bars_map)
        self.assertEqual(live_rule, "gate")
        self.assertEqual(sorted(r["sym"] for r in live_sel), ["A", "B", "C", "D", "F"])

    def test_update_shadow_tracks_quarters_held(self) -> None:
        ledger = {"nav0": 1_000_000.0, "shadow": {}}
        bars_map = {s: _bars(10.0) for s in ("A", "B", "C")}

        mk1 = vp.update_shadow(ledger, "v1-minhold2q", ["A", "B"], bars_map, "2026-06-30")
        self.assertEqual(mk1["held_quarters"], {"A": 1, "B": 1})
        self.assertIsNone(mk1["turnover"])  # seed obs: no prior book

        mk2 = vp.update_shadow(ledger, "v1-minhold2q", ["A", "C"], bars_map, "2026-09-30")
        self.assertEqual(mk2["held_quarters"], {"A": 2, "C": 1})
        self.assertEqual(ledger["shadow"]["v1-minhold2q"]["held_quarters"], {"A": 2, "C": 1})
        # max(sells, buys): B exits (1/2) and C enters (1/2) -> 0.5
        self.assertAlmostEqual(mk2["turnover"], 0.5)

    def test_update_shadow_backcompat_missing_held_quarters(self) -> None:
        ledger = {
            "nav0": 1_000_000.0,
            "shadow": {"v1-minhold2q": {"nav": 1_000_000.0, "date": "2026-06-30", "names": ["A"]}},
        }
        bars_map = {"A": _bars(10.0), "B": _bars(10.0)}
        mk = vp.update_shadow(ledger, "v1-minhold2q", ["A", "B"], bars_map, "2026-09-30")
        self.assertEqual(mk["held_quarters"], {"A": 2, "B": 1})
        self.assertAlmostEqual(mk["turnover"], 0.5)  # B enters: 1/2 buys


if __name__ == "__main__":
    unittest.main()
