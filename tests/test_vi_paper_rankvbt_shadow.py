"""vi-paper 'rankvbt' shadow variant (card vi-scorer-semantics-respec /
OPS-2452).

Metric-level rank projection — the scorer evidenced by the PIT book
sim (pit:rank in docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-
15.json). Coverage: registration, cross-sectional rank ordering, the
shared-MOS gate, missing-panel exclusion, shadow_select plumbing, the
vietc requirement, and fetch_rank_panels cache-age freshness. Panels
and bars are synthetic fixtures; vietc is the real vi-backtest module.
No network.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vp = _load("vi_paper", REPO / "scripts" / "trading" / "vi" / "vi-paper.py")
vbt = _load("vi_backtest", REPO / "scripts" / "trading" / "vi" / "vi-backtest.py")

FY = ["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31",
      "2025-12-31"]
TODAY = "2026-06-30"
_T = int(datetime(2026, 6, 30, tzinfo=timezone.utc).timestamp())


def _panel(ni, eq, assets, debt, cash, ebit, da, opinc, rev, gp,
           int_exp, capex, rd, fcf, ocf, shares, nppe, gw):
    """Synthetic vi-backtest annual panel {type:{asOfDate:val}} — five
    FYs, all eligible under the 150d publication lag at TODAY."""
    p = {}

    def put(t, vals):
        p[t] = {d: float(v) for d, v in zip(FY, vals)}
    put("annualNetIncome", ni)
    put("annualNetIncomeCommonStockholders", ni)
    put("annualStockholdersEquity", eq)
    put("annualTotalAssets", assets)
    put("annualTotalDebt", debt)
    put("annualLongTermDebt", [8] * 5)
    put("annualCurrentDebt", [2] * 5)
    put("annualCashAndCashEquivalents", cash)
    put("annualEBIT", ebit)
    put("annualDepreciationAndAmortization", da)
    put("annualOperatingIncome", opinc)
    put("annualOperatingRevenue", rev)
    put("annualGrossProfit", gp)
    put("annualInterestExpense", int_exp)
    put("annualInterestExpenseNonOperating", [0] * 5)
    put("annualCapitalExpenditure", capex)
    put("annualResearchAndDevelopment", rd)
    put("annualFreeCashFlow", fcf)
    put("annualOperatingCashFlow", ocf)
    put("annualOrdinarySharesNumber", shares)
    put("annualShareIssued", shares)
    put("annualNetPPE", nppe)
    put("annualGoodwillAndOtherIntangibleAssets", gw)
    return p


PANELS = {
    # dominant on nearly every metric -> top rank score
    "GOOD.BK": _panel([10, 11, 12, 13, 14], [50, 52, 55, 58, 62],
                      [100] * 5, [10] * 5, [15] * 5, [25] * 5, [5] * 5,
                      [22] * 5, [100] * 5, [60] * 5, [2] * 5, [-5] * 5,
                      [3] * 5, [17] * 5, [25] * 5, [100] * 5, [40] * 5,
                      [10] * 5),
    # middling everywhere -> mid rank score
    "MID.BK": _panel([4, 5, 4, 6, 5], [45, 46, 47, 48, 50], [90] * 5,
                     [20] * 5, [5] * 5, [12] * 5, [3] * 5, [9] * 5,
                     [90] * 5, [40] * 5, [3] * 5, [-8] * 5, [1] * 5,
                     [6] * 5, [10] * 5, [60] * 5, [35] * 5, [5] * 5),
    # losses, leverage, negative yields -> bottom rank score
    "BAD.BK": _panel([-2, -4, -3, -5, -1], [25] * 5, [70] * 5,
                     [35] * 5, [1] * 5, [3] * 5, [1] * 5,
                     [-2, -5, -1, -6, -3], [80] * 5, [-10] * 5, [6] * 5,
                     [-2] * 5, [0] * 5, [-4] * 5, [-3] * 5, [200] * 5,
                     [50] * 5, [15] * 5),
}


def _bars(close: float, divs: bool = False) -> dict:
    days = [_T - 3 * 86400, _T - 2 * 86400, _T - 86400, _T]
    return {"bars": [[t, close, close, close, close, 1000, close]
                     for t in days],
            "divs": [[_T - 400 * 86400, 0.5], [_T - 100 * 86400, 0.5]]
            if divs else []}


BARS = {"GOOD.BK": _bars(2.0, divs=True),
        "MID.BK": _bars(3.0, divs=True),
        "BAD.BK": _bars(5.0)}

ROWS = [{"sym": "GOOD.BK", "score": 50.0, "gate": True,
         "mos_flag": True},
        {"sym": "MID.BK", "score": 50.0, "gate": True,
         "mos_flag": True},
        {"sym": "BAD.BK", "score": 50.0, "gate": True,
         "mos_flag": True}]

VARIANT = next(v for v in vp.SHADOW_VARIANTS if v["id"] == "vbt-rank")


class TestRankvbtRegistration(unittest.TestCase):
    def test_registered(self):
        self.assertEqual(VARIANT["projection"], "rankvbt")
        self.assertIsNone(VARIANT.get("sector_cap"))
        self.assertNotIn("pct_gate", VARIANT)
        self.assertNotIn("top_n", VARIANT)


class TestRankvbtView(unittest.TestCase):
    def _view(self, rows=None, panels=None, bars=None):
        return vp.variant_view(
            VARIANT, rows if rows is not None else ROWS,
            bars_map=bars if bars is not None else BARS,
            vietc=vbt, today=TODAY,
            rank_panels=PANELS if panels is None else panels)

    def test_scores_order_and_range(self):
        view = self._view()
        by = {r["sym"]: r for r in view}
        self.assertEqual(set(by), {"GOOD.BK", "MID.BK", "BAD.BK"})
        self.assertGreater(by["GOOD.BK"]["score"], by["MID.BK"]["score"])
        self.assertGreater(by["MID.BK"]["score"], by["BAD.BK"]["score"])
        for r in view:
            self.assertIsNotNone(r["score"])
            self.assertTrue(0.0 <= r["score"] <= 100.0)

    def test_gate_needs_score_and_mos(self):
        view = self._view()
        by = {r["sym"]: r for r in view}
        # GOOD/MID rank >=60 with mos_flag -> gated; BAD <60 -> not,
        # even though its live row carries mos_flag=True.
        self.assertTrue(by["GOOD.BK"]["gate"])
        self.assertTrue(by["MID.BK"]["gate"])
        self.assertFalse(by["BAD.BK"]["gate"])
        # mos_flag=False vetoes a high rank score too
        rows = [dict(r) for r in ROWS]
        rows[0]["mos_flag"] = False
        view2 = self._view(rows=rows)
        self.assertFalse({r["sym"]: r for r in view2}["GOOD.BK"]["gate"])

    def test_missing_panel_excluded(self):
        panels = {k: v for k, v in PANELS.items() if k != "MID.BK"}
        view = self._view(panels=panels)
        self.assertNotIn("MID.BK", {r["sym"] for r in view})

    def test_requires_vietc(self):
        with self.assertRaises(ValueError):
            vp.variant_view(VARIANT, ROWS, bars_map=BARS,
                            vietc=None, today=TODAY,
                            rank_panels=PANELS)


class TestRankvbtSelect(unittest.TestCase):
    def test_shadow_select_end_to_end(self):
        rule, sel, notes = vp.shadow_select(
            VARIANT, ROWS, BARS, {}, vietc=vbt, today=TODAY,
            rank_panels=PANELS)
        # 2 gated < MIN_GATE -> stock top-quintile fallback, picks
        # ordered by rank score (pit:rank selection semantics).
        self.assertEqual(rule, "top-quintile")
        self.assertEqual([r["sym"] for r in sel],
                         ["GOOD.BK", "MID.BK", "BAD.BK"])

    def test_gate_rule_when_enough_pass(self):
        # widen the universe so >=5 names gate -> 'gate' rule, not
        # the quintile fallback. Clone GOOD/MID fixtures under new
        # syms (rank ties are fine — ordering still deterministic
        # enough for the rule assertion).
        rows, bars, panels = [], {}, {}
        for i in range(6):
            sym = f"G{i}.BK"
            rows.append({"sym": sym, "score": 50.0, "gate": True,
                         "mos_flag": True})
            bars[sym] = _bars(2.0, divs=True)
            panels[sym] = PANELS["GOOD.BK"]
        for i in range(4):
            sym = f"B{i}.BK"
            rows.append({"sym": sym, "score": 50.0, "gate": True,
                         "mos_flag": True})
            bars[sym] = _bars(5.0)
            panels[sym] = PANELS["BAD.BK"]
        rule, sel, _ = vp.shadow_select(
            VARIANT, rows, bars, {}, vietc=vbt, today=TODAY,
            rank_panels=panels)
        self.assertEqual(rule, "gate")
        self.assertEqual(len(sel), 6)
        self.assertTrue(all(r["sym"].startswith("G") for r in sel))


class _FakeVbt:
    """fetch_rank_panels stand-in: records (sym, refresh) calls."""

    def __init__(self, cache_paths):
        self.calls = []
        self._paths = cache_paths

    def _ts_cache(self, sym):
        return self._paths[sym]

    def fetch_timeseries(self, sym, refresh):
        self.calls.append((sym, refresh))
        return {"annualNetIncome": {"2024-12-31": 1.0}}


class TestFetchRankPanels(unittest.TestCase):
    def _args(self, refresh=False, max_age=75):
        return SimpleNamespace(refresh=refresh, fund_max_age=max_age)

    def test_missing_cache_forces_fetch(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.json"
            fake = _FakeVbt({"X.BK": missing})
            out = vp.fetch_rank_panels(fake, ["X.BK"], self._args())
            self.assertEqual(fake.calls, [("X.BK", True)])
            self.assertIn("X.BK", out)

    def test_fresh_cache_does_not_refetch(self):
        with tempfile.TemporaryDirectory() as td:
            fresh = Path(td) / "X.BK.json"
            fresh.write_text("{}")
            fake = _FakeVbt({"X.BK": fresh})
            out = vp.fetch_rank_panels(fake, ["X.BK"], self._args())
            self.assertEqual(fake.calls, [("X.BK", False)])
            self.assertIn("X.BK", out)

    def test_stale_cache_and_hard_refresh_refetch(self):
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "X.BK.json"
            stale.write_text("{}")
            old = time.time() - 100 * 86400
            os.utime(stale, (old, old))
            fake = _FakeVbt({"X.BK": stale})
            vp.fetch_rank_panels(fake, ["X.BK"], self._args())
            self.assertEqual(fake.calls[-1], ("X.BK", True))
            fake2 = _FakeVbt({"X.BK": stale})
            vp.fetch_rank_panels(fake2, ["X.BK"],
                                 self._args(refresh=True))
            self.assertEqual(fake2.calls[-1], ("X.BK", True))


if __name__ == "__main__":
    unittest.main()
