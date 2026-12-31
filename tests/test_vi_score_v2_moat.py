"""vi-score.py scorer-v2 moat pillar coverage (card vi-moat-proxy-replace).

Synthetic fundamentals records only — no network. Locks in the two
properties the card depends on:

  1. v1 moat_proxies is the flat ~0.325 default for every name
     (revenue never resolves under v1 -> capex_rev/rd_rev/margin-CV
     all fall to neutral terms).
  2. scorer="v2" resolves revenue from annualOperatingRevenue and the
     moat pillar discriminates: stable margins + low capex/rev + real
     R&D intensity score high; volatile margins + heavy capex + no R&D
     score low.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "vi" / "vi-score.py"

spec = importlib.util.spec_from_file_location("vi_score", SCRIPT)
vs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vs)


def _series(vals, start_year: int = 2021) -> dict:
    return {f"{start_year + i}-12-31": float(v)
            for i, v in enumerate(vals)}


def _rec(symbol: str, rev, opinc, gp, capex, rd, ni) -> dict:
    n = len(rev)
    ts = {
        "annualOperatingRevenue": _series(rev),
        "annualOperatingIncome": _series(opinc),
        "annualGrossProfit": _series(gp),
        "annualCapitalExpenditure": _series(capex),
        "annualNetIncome": _series(ni),
        "annualFreeCashFlow": _series([1e9] * n),
        "annualStockholdersEquity": _series([5e9] * n),
        "annualTotalAssets": _series([8e9] * n),
        "annualTotalDebt": _series([1e9] * n),
        "annualCashAndCashEquivalents": _series([0.5e9] * n),
        "annualEBIT": _series([1.0e9] * n),
        "annualDepreciationAndAmortization": _series([0.2e9] * n),
        "annualInterestExpense": _series([0.05e9] * n),
    }
    if rd is not None:
        ts["annualResearchAndDevelopment"] = _series(rd)
    return {"symbol": symbol, "quoteSummary": {}, "timeseries": ts}


# stable margins, asset-light (3% capex/rev), R&D-intensive (12% rd/rev)
STABLE = _rec("STABLE", [10e9] * 5, [1.5e9] * 5, [4e9] * 5,
              [-0.3e9] * 5, [1.2e9] * 5, [1e9] * 5)
# volatile margins, capex-heavy (30% capex/rev), no R&D
VOLATILE = _rec("VOLAT", [10e9] * 5,
                [0.5e9, 1.5e9, -0.2e9, 2e9, 0.8e9],
                [2e9, 5e9, 1e9, 6e9, 2.5e9],
                [-3e9] * 5, None,
                [0.5e9, 1e9, 0.4e9, 1.2e9, 0.7e9])


class TestV1MoatFlat(unittest.TestCase):
    def test_v1_moat_is_flat_default(self):
        for rec in (STABLE, VOLATILE):
            m = vs.compute_metrics(rec, "v1")
            _, comps = vs.score(m, "TH", "v1")
            # revenue unresolved under v1 -> every proxy at its
            # neutral/default term -> identical moat for every name
            self.assertAlmostEqual(comps["moat_proxies"], 0.325, places=3)
            self.assertIsNone(m["capex_rev"])
            self.assertIsNone(m["rd_rev"])


class TestV2MoatDiscriminates(unittest.TestCase):
    def test_v2_moat_separates_names(self):
        m_s = vs.compute_metrics(STABLE, "v2")
        m_v = vs.compute_metrics(VOLATILE, "v2")
        _, c_s = vs.score(m_s, "TH", "v2")
        _, c_v = vs.score(m_v, "TH", "v2")
        # real inputs resolved
        self.assertIsNotNone(m_s["revenue"])
        self.assertAlmostEqual(m_s["capex_rev"], 0.03, places=3)
        self.assertAlmostEqual(m_s["rd_rev"], 0.12, places=3)
        self.assertIsNotNone(m_s["op_margin_cv_ts"])
        self.assertIsNotNone(m_s["gp_margin_cv_ts"])
        # moat pillar discriminates, not flat
        self.assertGreater(c_s["moat_proxies"], 0.8)
        self.assertLess(c_v["moat_proxies"], 0.4)
        self.assertGreater(c_s["moat_proxies"], c_v["moat_proxies"] + 0.4)

    def test_v2_moat_uses_three_proxy_groups(self):
        # margin-CV-only difference: same capex/rd, different margin
        # stability -> moat must move (the margin-CV leg is live, not
        # just capex+rd)
        steady = _rec("STEADY", [10e9] * 5, [1.5e9] * 5, [4e9] * 5,
                      [-0.3e9] * 5, [1.2e9] * 5, [1e9] * 5)
        noisy = _rec("NOISY", [10e9] * 5,
                     [0.2e9, 2.8e9, 0.4e9, 2.6e9, 0.5e9],
                     [2e9, 6e9, 2.5e9, 5.5e9, 2.2e9],
                     [-0.3e9] * 5, [1.2e9] * 5, [1e9] * 5)
        _, c1 = vs.score(vs.compute_metrics(steady, "v2"), "TH", "v2")
        _, c2 = vs.score(vs.compute_metrics(noisy, "v2"), "TH", "v2")
        self.assertGreater(c1["moat_proxies"], c2["moat_proxies"])


if __name__ == "__main__":
    unittest.main()
