"""candle_screen stats — BH-FDR, Newey-West halves, verdict rule,
1h forward-return day mapping (edge-exhaust-candlestick-screen).

Synthetic coverage only — no repo data, no network.
"""

from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = (REPO / "experiments" / "trading-strategy-eval"
          / "candle_screen.py")

spec = importlib.util.spec_from_file_location("candle_screen", SCRIPT)
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


class TestBhFlags(unittest.TestCase):
    def test_basic(self):
        # 4 tests, q=0.05: thresholds 0.0125/0.025/0.0375/0.05
        flags = cs._bh_flags([0.001, 0.02, 0.04, 0.5])
        # p=0.001 <= 0.0125 reject; 0.02 <= 0.025 reject;
        # 0.04 <= 0.0375? no -> but BH takes largest k where p_(k)<=k/m*q:
        # sorted ps: 0.001,0.02,0.04,0.5 -> k=2 qualifies (0.02<=0.025),
        # k=3 fails (0.04>0.0375) -> reject first 2 only
        self.assertEqual(list(flags), [True, True, False, False])

    def test_all_reject(self):
        flags = cs._bh_flags([0.001, 0.002, 0.003])
        self.assertEqual(list(flags), [True, True, True])

    def test_none_reject(self):
        flags = cs._bh_flags([0.5, 0.6, 0.7])
        self.assertEqual(list(flags), [False, False, False])


class TestNwStats(unittest.TestCase):
    def test_too_few(self):
        r = cs._nw_stats([0.01, 0.02], 1)
        self.assertTrue(math.isnan(r["t"]))

    def test_zero_variance(self):
        r = cs._nw_stats([0.01] * 10, 2)
        self.assertEqual(r["t"], 0.0)

    def test_positive_edge(self):
        diffs = [0.01 + (0.001 if i % 2 else -0.001) for i in range(60)]
        r = cs._nw_stats(diffs, 4)
        self.assertAlmostEqual(r["edge"], 0.01, places=6)
        self.assertGreater(r["t"], 0)

    def test_nw_lag_reduces_t_on_overlap(self):
        # positively autocorrelated diffs: NW lag should shrink |t|
        diffs = [0.005 * math.sin(i / 3.0) + 0.002 for i in range(120)]
        t0 = cs._nw_stats(diffs, 0)["t"]
        t4 = cs._nw_stats(diffs, 4)["t"]
        self.assertLess(abs(t4), abs(t0))


class TestSplitHalf(unittest.TestCase):
    def test_median_split(self):
        diffs = list(range(10))
        a, b = cs._split_half(diffs)
        self.assertEqual(a, list(range(5)))
        self.assertEqual(b, list(range(5, 10)))

    def test_too_short(self):
        self.assertEqual(cs._split_half([1, 2, 3, 4, 5]), (None, None))


class TestVerdicts(unittest.TestCase):
    def _cell(self, edge=0.01, p=0.001, mean_net=0.005,
              is_edge=0.01, oos_edge=0.01):
        return dict(n_sig=100, n_days=50, edge=edge, t=3.0, p=p,
                    mean_sig=0.008, mean_net=mean_net,
                    is_edge=is_edge, is_t=1.0, oos_edge=oos_edge,
                    oos_t=1.0, is_n=25, oos_n=25)

    def test_survivor(self):
        grid = {"a|h1": self._cell(), "b|h1": self._cell(p=0.9)}
        grid, surv = cs._verdicts(grid)
        self.assertTrue(grid["a|h1"]["survives"])
        self.assertFalse(grid["b|h1"]["survives"])
        self.assertEqual(len(surv), 1)

    def test_net_negative_fails(self):
        grid = {"a|h1": self._cell(mean_net=-0.001),
                "b|h1": self._cell(p=0.9)}
        _, surv = cs._verdicts(grid)
        self.assertEqual(surv, [])

    def test_sign_flip_fails(self):
        grid = {"a|h1": self._cell(is_edge=0.01, oos_edge=-0.01),
                "b|h1": self._cell(p=0.9)}
        _, surv = cs._verdicts(grid)
        self.assertEqual(surv, [])

    def test_nan_edge_fails(self):
        grid = {"a|h1": self._cell(edge=float("nan")),
                "b|h1": self._cell(p=0.9)}
        _, surv = cs._verdicts(grid)
        self.assertEqual(surv, [])


class TestForwardReturnsDays(unittest.TestCase):
    def _bars(self):
        # 3 bars on day1, 2 on day2 — ts chosen so ICT date flips
        # between 2024-01-02 and 2024-01-03 (UTC+7)
        cs_bar = cs.cb.Bar
        return [
            cs_bar(t=1704118800, o=10, h=11, l=9, c=10.5, v=100),  # day1 09:00Z? -> ICT 16:00 day1
            cs_bar(t=1704122400, o=10.5, h=11, l=10, c=11.0, v=100),
            cs_bar(t=1704153600, o=11, h=12, l=10.5, c=11.5, v=100),  # next day
            cs_bar(t=1704157200, o=11.5, h=12, l=11, c=11.8, v=100),
        ]

    def test_h1_uses_next_day_last_close(self):
        bars = self._bars()
        rows, dates, di = cs.forward_returns_days(bars, (1,))
        # verify day grouping
        self.assertEqual(len(set(dates)), 2)
        # every bar on day0 should have h=1 -> last close of day1
        last_d1 = bars[-1].c
        for i, b in enumerate(bars[:2]):
            self.assertAlmostEqual(rows[i][1], last_d1 / b.c - 1)
        # last day has no h=1 forward
        self.assertNotIn(1, rows[-1])


if __name__ == "__main__":
    unittest.main()
