"""vi-us-edgar adapter unit tests (card vi-us-build-edgar-adapter-
universe-secto-3c0d75).

Offline: synthetic companyfacts-shaped dicts — no network. Covers the
pilot-identified hazards: fp=='FY' instant filtering, ~1y duration
window, latest-filed dedupe (10-K/A restatements), asof PIT filtering,
fallback-chain tag pick by most-recent-FY, and the shares fallback
order (wavg -> dei fresh -> eps-implied -> yahoo secondary).
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ed = _load("vi_us_edgar", "scripts/trading/vi/vi-us-edgar.py")


def _facts(usgaap=None, dei=None):
    return {"facts": {"us-gaap": usgaap or {}, "dei": dei or {}}}


def _dur(tag_entries):
    """Wrap entries as a us-gaap concept node."""
    return {"units": {"USD": tag_entries}}


def _e(end, val, start=None, filed="2025-02-15", fp=None, form="10-K"):
    d = {"end": end, "val": val, "filed": filed, "form": form,
         "accn": "x", "fy": 2025, "fp": fp}
    if start:
        d["start"] = start
    return d


class TestAnnualSeries(unittest.TestCase):
    def test_duration_window_annual_only(self):
        facts = _facts(usgaap={"NetIncomeLoss": _dur([
            _e("2024-12-31", 100, start="2024-01-01"),
            _e("2024-12-31", 100, start="2024-01-01",
               filed="2025-02-15"),          # 10-K original
            _e("2024-12-31", 105, start="2024-01-01",
               filed="2025-06-01", form="10-K/A"),  # restatement wins
            _e("2024-06-30", 50, start="2024-01-01"),  # ~half year: drop
            _e("2024-12-31", 999, start="2023-07-01"),  # 18mo: drop
        ])})
        s = ed.annual_series(facts, "NetIncomeLoss")
        self.assertEqual(s, {"2024-12-31": 105.0})

    def test_instant_fp_fy_filter(self):
        # quarterly instants must not leak into the annual series
        facts = _facts(usgaap={"StockholdersEquity": _dur([
            _e("2024-12-31", 500, fp="FY"),
            _e("2024-09-30", 480, fp="Q3"),
            _e("2024-06-30", 470, fp="Q2"),
            _e("2024-03-31", 460, fp="Q1"),
        ])})
        s = ed.annual_series(facts, "StockholdersEquity")
        self.assertEqual(s, {"2024-12-31": 500.0})

    def test_instant_unfiltered_fallback(self):
        # filer that never tags fp -> keep everything deduped by end
        facts = _facts(usgaap={"StockholdersEquity": _dur([
            _e("2024-12-31", 500),
            _e("2024-09-30", 480),
        ])})
        s = ed.annual_series(facts, "StockholdersEquity")
        self.assertEqual(len(s), 2)

    def test_asof_pit_filter(self):
        facts = _facts(usgaap={"NetIncomeLoss": _dur([
            _e("2023-12-31", 90, start="2023-01-01",
               filed="2024-02-20"),
            _e("2024-12-31", 100, start="2024-01-01",
               filed="2025-02-20"),
        ])})
        s = ed.annual_series(facts, "NetIncomeLoss",
                             asof="2024-12-31")
        self.assertNotIn("2024-12-31", s)
        self.assertEqual(s.get("2023-12-31"), 90.0)


class TestPick(unittest.TestCase):
    def test_prefers_tag_reaching_latest_fy(self):
        # V-style migration: old tag stops 2011, new tag current
        old = {f"{y}-12-31": 1.0 for y in range(2007, 2012)}
        new = {f"{y}-12-31": 2.0 for y in range(2007, 2026)}
        facts = _facts(usgaap={
            "StockholdersEquity": {"units": {"USD": [
                _e(d, v, fp="FY") for d, v in old.items()]}},
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest":
                {"units": {"USD": [
                    _e(d, v, fp="FY") for d, v in new.items()]}},
        })
        tag, s, missing = ed.pick(facts, "equity")
        self.assertIn("IncludingPortion", tag)
        self.assertEqual(max(s), "2025-12-31")


class TestExtractMetrics(unittest.TestCase):
    def _base_facts(self):
        fy = lambda y, ni, eq, rev, ocf, capex, sh: None
        entries = {
            "NetIncomeLoss": [
                _e(f"{y}-12-31", ni, start=f"{y}-01-01")
                for y, ni in ((2021, 90e9), (2022, 95e9),
                              (2023, 100e9), (2024, 110e9),
                              (2025, 120e9))],
            "StockholdersEquity": [
                _e("2025-12-31", 200e9, fp="FY"),
                _e("2024-12-31", 190e9, fp="FY")],
            "RevenueFromContractWithCustomerExcludingAssessedTax": [
                _e(f"{y}-12-31", rev, start=f"{y}-01-01")
                for y, rev in ((2023, 380e9), (2024, 400e9),
                               (2025, 420e9))],
            "NetCashProvidedByUsedInOperatingActivities": [
                _e(f"{y}-12-31", ocf, start=f"{y}-01-01")
                for y, ocf in ((2023, 110e9), (2024, 115e9),
                               (2025, 120e9))],
            "PaymentsToAcquirePropertyPlantAndEquipment": [
                _e(f"{y}-12-31", -capex, start=f"{y}-01-01")
                for y, capex in ((2023, 10e9), (2024, 11e9),
                                 (2025, 12e9))],
            "WeightedAverageNumberOfDilutedSharesOutstanding": [
                {"end": f"{y}-12-31", "val": sh, "filed": f"{y+1}-02-01",
                 "start": f"{y}-01-01", "form": "10-K", "unit": "shares"}
                for y, sh in ((2023, 15.6e9), (2024, 15.5e9),
                              (2025, 15.4e9))],
        }
        return _facts(usgaap={
            k: {"units": {("shares" if k.startswith("Weighted") else "USD"):
                          v}} for k, v in entries.items()})

    def test_shares_chain_xbrl_wavg(self):
        m = ed.extract_metrics("TEST", self._base_facts(), 100.0,
                               "Technology")
        self.assertEqual(m["tags"]["shares_src"], "xbrl_wavg")
        self.assertAlmostEqual(m["shares"], 15.4e9)

    def test_shares_yahoo_secondary_fill(self):
        # strip wavg tags -> falls to dei/even eps; give none, yahoo fills
        facts = self._base_facts()
        facts["facts"]["us-gaap"].pop(
            "WeightedAverageNumberOfDilutedSharesOutstanding")
        facts["facts"]["us-gaap"].pop(
            "WeightedAverageNumberOfSharesOutstandingBasic", None)
        m = ed.extract_metrics("TEST", facts, 100.0, "Technology",
                               yahoo_fill={"shares": 16e9,
                                           "held_insiders": 0.02})
        # eps_implied may fire first (NI/EPS tag absent -> no eps) —
        # no eps_dil tag in fixture, dei absent -> yahoo fill
        self.assertEqual(m["tags"]["shares_src"], "yahoo_secondary")
        self.assertEqual(m["shares"], 16e9)
        self.assertEqual(m["held_insiders"], 0.02)

    def test_shares_millions_unit_rescale(self):
        # MCD case: wavg tagged in millions under unit "shares"; dei
        # cover count anchors the true magnitude -> wavg x1e6.
        facts = self._base_facts()
        g = facts["facts"]["us-gaap"]
        g["WeightedAverageNumberOfDilutedSharesOutstanding"] = {
            "units": {"shares": [
                {"end": f"{y}-12-31", "val": v, "filed": f"{y+1}-02-01",
                 "start": f"{y}-01-01", "form": "10-K"}
                for y, v in ((2023, 15.6), (2024, 15.5),
                             (2025, 15.4))]}}
        facts["facts"]["dei"] = {
            "EntityCommonStockSharesOutstanding": {"units": {"shares": [
                _e("2025-12-31", 15.4e6, fp="FY"),
                _e("2024-12-31", 15.5e6, fp="FY"),
                _e("2023-12-31", 15.6e6, fp="FY") ]}}}
        m = ed.extract_metrics("TEST", facts, 100.0, "Technology")
        self.assertEqual(m["tags"]["shares_src"], "xbrl_wavg")
        self.assertAlmostEqual(m["shares"], 15.4e6)
        self.assertEqual(m["tags"].get("shares_wavg_scaled"), 1e6)

    def test_metrics_shape_matches_scorer(self):
        m = ed.extract_metrics("TEST", self._base_facts(), 100.0,
                               "Technology")
        for k in ("roe", "roic", "net_debt_ebitda", "ni_frac_pos",
                  "fcf_frac_pos", "fcf_yield", "earnings_yield",
                  "trailing_pe", "price_book", "dividend_yield",
                  "held_insiders", "has_fcf", "has_ni", "has_bs"):
            self.assertIn(k, m, k)
        # NI series present -> earnings consistency computable
        self.assertEqual(m["ni_frac_pos"], 1.0)
        self.assertEqual(m["ni_years"], 5)


class TestSectorAdjustments(unittest.TestCase):
    def test_financials_neutralized(self):
        import importlib.util as iu
        spec = iu.spec_from_file_location(
            "vi_us_score", REPO / "scripts" / "trading" / "vi" / "vi-us-score.py")
        vs = iu.module_from_spec(spec)
        spec.loader.exec_module(vs)
        excl, deg, ovr = vs.sector_adjustments("Financial Services")
        self.assertIsNone(excl)
        self.assertEqual(ovr, {"balance_sheet": 0.5,
                               "moat_proxies": 0.5})

    def test_reit_excluded(self):
        import importlib.util as iu
        spec = iu.spec_from_file_location(
            "vi_us_score", REPO / "scripts" / "trading" / "vi" / "vi-us-score.py")
        vs = iu.module_from_spec(spec)
        spec.loader.exec_module(vs)
        excl, _, _ = vs.sector_adjustments("Real Estate")
        self.assertEqual(excl, "reit_ffo_not_modeled")

    def test_utility_degraded(self):
        import importlib.util as iu
        spec = iu.spec_from_file_location(
            "vi_us_score", REPO / "scripts" / "trading" / "vi" / "vi-us-score.py")
        vs = iu.module_from_spec(spec)
        spec.loader.exec_module(vs)
        excl, deg, ovr = vs.sector_adjustments("Utilities")
        self.assertIsNone(excl)
        self.assertIn("fcf_leg_degraded", deg)
        self.assertIsNone(ovr)


if __name__ == "__main__":
    unittest.main()
