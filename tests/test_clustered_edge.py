"""clustered_edge stats — daily collapse + Newey-West (MED-2561).

Synthetic coverage: cross-sectional collapse kills same-day
correlation, NW lag shrinks t vs lag-0 on overlapping series, edge
math is exact. No network, no repo data.
"""

from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "experiments" / "trading-strategy-eval" / "clustered_edge.py"

spec = importlib.util.spec_from_file_location("clustered_edge", SCRIPT)
ce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ce)


class TestDayBaselines(unittest.TestCase):
    def test_mean_per_day(self):
        pairs = [("2024-01-02", 0.01), ("2024-01-02", 0.03),
                 ("2024-01-03", -0.02)]
        b = ce.day_baselines(pairs)
        self.assertAlmostEqual(b["2024-01-02"], 0.02)
        self.assertAlmostEqual(b["2024-01-03"], -0.02)

    def test_skips_none(self):
        b = ce.day_baselines([("2024-01-02", None), ("2024-01-02", 0.04)])
        self.assertAlmostEqual(b["2024-01-02"], 0.04)


class TestDailyCollapsedEdge(unittest.TestCase):
    def test_edge_is_daily_mean_of_diffs(self):
        # two signals day1 (+0.02,+0.04 -> mean .03), one day2 (+0.01)
        sig = [("d1", 0.02), ("d1", 0.04), ("d2", 0.01),
               ("d3", 0.03)]
        base = {"d1": 0.01, "d2": 0.02, "d3": 0.01}
        r = ce.daily_collapsed_edge(sig, base)
        # diffs: .02, -.01, .02 -> mean .01
        self.assertAlmostEqual(r["edge"], 0.01)
        self.assertEqual(r["n_days"], 3)

    def test_same_day_collapse_beats_pooled(self):
        # 100 signals all on ONE day with identical +0.05 vs baseline 0:
        # pooled naive t would be huge; daily collapse has n_days=1
        # -> insufficient, t nan. That IS the point: no fake significance.
        sig = [("d1", 0.05)] * 100
        r = ce.daily_collapsed_edge(sig, {"d1": 0.0})
        self.assertTrue(math.isnan(r["t"]))
        self.assertEqual(r["n_days"], 1)

    def test_nw_lag_reduces_t_on_correlated_series(self):
        # smooth sinusoid + offset: strongly positively autocorrelated
        # residuals -> NW with lag must shrink |t| vs lag-0.
        n = 120
        days = [f"2024-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}"
                for i in range(n)]
        vals = [0.01 + 0.004 * math.sin(i / 4.0) for i in range(n)]
        sig = list(zip(days, vals))
        base = {d: 0.0 for d in days}
        a = ce.daily_collapsed_edge(sig, base, nw_lag=0)
        b = ce.daily_collapsed_edge(sig, base, nw_lag=10)
        self.assertLess(abs(b["t"]), abs(a["t"]))

    def test_skips_days_without_baseline(self):
        sig = [("d1", 0.05), ("dX", 0.09), ("d2", 0.01),
               ("d3", 0.02)]
        base = {"d1": 0.0, "d2": 0.0, "d3": 0.0}
        r = ce.daily_collapsed_edge(sig, base)
        self.assertEqual(r["n_days"], 3)


if __name__ == "__main__":
    unittest.main()
