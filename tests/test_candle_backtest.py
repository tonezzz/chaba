"""candle-backtest pattern detectors + stats (card candlestick-backtester-tooling).

Synthetic-bar coverage for the 14 patterns, trend context, Welch edge/t
stats and the bar-cache coverage check. No network.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "candle-backtest.py"
sys.path.insert(0, str(REPO / "scripts"))

spec = importlib.util.spec_from_file_location("candle_backtest", SCRIPT)
cb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cb)

# fetch-layer privates moved to trading_core.market_data.bars (OPS-3707)
from trading_core.market_data import bars as _md_bars  # noqa: E402

Bar = cb.Bar


def _bar(o, h, l, c, t=0):
    return Bar(t, float(o), float(h), float(l), float(c), 0.0)


def _downtrend(n=13, c0=100.0, step=2.0):
    """n bear bars, each closing `step` lower; body = 50% of range."""
    bars = []
    for i in range(n):
        c = c0 - step * i
        o = c + step
        bars.append(_bar(o, o + step / 2, c - step / 2, c, i))
    return bars


def _uptrend(n=13, c0=100.0, step=2.0):
    """n bull bars, each closing `step` higher; body = 100% of range."""
    bars = []
    for i in range(n):
        c = c0 + step * i
        o = c - step
        bars.append(_bar(o, c, o, c, i))
    return bars


class DetectTests(unittest.TestCase):
    def test_all_pattern_keys_present(self):
        out = cb.detect(_downtrend() + [_bar(1, 2, 0, 1)])
        self.assertEqual(len(out), 14)
        for name in ("hammer", "evening_star", "three_black_crows"):
            self.assertIn(name, out)

    def test_hammer_requires_downtrend(self):
        # hammer shape: small body near top, long lower shadow
        ham = _bar(77.0, 77.3, 68.0, 76.0)
        down = cb.detect(_downtrend() + [ham])
        self.assertIn(13, down["hammer"])
        self.assertNotIn(13, down["hanging_man"])

        man = _bar(125.2, 126.0, 117.0, 125.8)
        up = cb.detect(_uptrend() + [man])
        self.assertIn(13, up["hanging_man"])
        self.assertNotIn(13, up["hammer"])

    def test_inverted_hammer_vs_shooting_star(self):
        # small body near bottom, long upper shadow
        star = _bar(76.0, 85.0, 75.8, 76.4)
        down = cb.detect(_downtrend() + [star])
        self.assertIn(13, down["inverted_hammer"])
        self.assertNotIn(13, down["shooting_star"])

        star = _bar(125.0, 134.0, 124.8, 125.4)
        up = cb.detect(_uptrend() + [star])
        self.assertIn(13, up["shooting_star"])
        self.assertNotIn(13, up["inverted_hammer"])

    def test_engulfing_pair(self):
        bear = _bar(75.0, 75.5, 73.5, 74.0)
        bull = _bar(73.0, 77.5, 72.5, 77.0)
        down = cb.detect(_downtrend() + [bear, bull])
        self.assertIn(14, down["bullish_engulfing"])

        bullp = _bar(125.0, 126.5, 124.5, 126.0)
        bearp = _bar(127.0, 127.5, 122.5, 123.0)
        up = cb.detect(_uptrend() + [bullp, bearp])
        self.assertIn(14, up["bearish_engulfing"])

    def test_morning_and_evening_star(self):
        # morning star at i=15: long bear, small low star, long bull
        bars = _downtrend()
        bars += [
            _bar(75.0, 75.5, 70.5, 71.0),    # 13 long bear
            _bar(70.5, 71.5, 69.8, 70.9),    # 14 small body, low
            _bar(71.0, 76.5, 70.5, 76.0),    # 15 long bull above mid
        ]
        out = cb.detect(bars)
        self.assertIn(15, out["morning_star"])
        self.assertNotIn(15, out["evening_star"])

        # evening star mirror at i=15
        bars = _uptrend()
        bars += [
            _bar(125.0, 129.5, 124.5, 129.0),   # 13 long bull
            _bar(129.5, 130.5, 128.8, 129.9),   # 14 small body, high
            _bar(128.0, 128.5, 122.5, 123.0),   # 15 long bear below mid
        ]
        out = cb.detect(bars)
        self.assertIn(15, out["evening_star"])
        self.assertNotIn(15, out["morning_star"])

    def test_piercing_and_dark_cloud(self):
        # piercing: prev bear, cur bull opens below prev close,
        # closes above prev-body midpoint but below prev open
        bars = _downtrend() + [
            _bar(75.0, 75.5, 73.5, 74.0),     # 13 bear (body 74..75)
            _bar(73.5, 75.2, 73.2, 74.8),     # 14 bull: o<74, 74.5<c<75
        ]
        out = cb.detect(bars)
        self.assertIn(14, out["piercing"])

        # dark cloud: prev bull, cur bear opens above prev close,
        # closes below prev-body midpoint but above prev open
        bars = _uptrend() + [
            _bar(123.0, 124.0, 121.5, 123.5),  # 13 bull (body 123..123.5)
            _bar(124.5, 124.8, 120.5, 123.1),  # 14 bear: o>123.5,
                                             # 123<c<123.25
        ]
        out = cb.detect(bars)
        self.assertIn(14, out["dark_cloud_cover"])

    def test_tweezers(self):
        bars = _downtrend() + [
            _bar(75.0, 75.5, 72.0, 74.0),     # 13 bear, low=72
            _bar(73.0, 77.5, 72.0, 77.0),     # 14 bull, same low
        ]
        out = cb.detect(bars)
        self.assertIn(14, out["tweezer_bottom"])

        bars = _uptrend() + [
            _bar(124.0, 127.0, 123.5, 126.0),  # 13 bull, high=127
            _bar(126.0, 127.0, 121.5, 122.0),  # 14 bear, same high
        ]
        out = cb.detect(bars)
        self.assertIn(14, out["tweezer_top"])

    def test_soldiers_and_crows(self):
        bars = _downtrend() + [
            _bar(79.0, 82.5, 78.5, 82.0),    # 13 bull, body 3 rng 4
            _bar(81.0, 84.5, 80.5, 84.0),    # 14 bull, o in [79,82]
            _bar(83.0, 86.5, 82.5, 86.0),    # 15 bull, o in [82,84]
        ]
        out = cb.detect(bars)
        self.assertIn(15, out["three_white_soldiers"])

        bars = _uptrend() + [
            _bar(123.0, 123.5, 119.5, 120.0),  # 13 bear
            _bar(121.0, 121.5, 117.5, 118.0),  # 14 bear, o in [120,123]
            _bar(119.0, 119.5, 115.5, 116.0),  # 15 bear, o in [118,121]
        ]
        out = cb.detect(bars)
        self.assertIn(15, out["three_black_crows"])

    def test_no_signals_without_trend(self):
        # flat prices -> 10d momentum == 0 -> no reversal signals
        bars = [_bar(100, 100.5, 99.5, 100.0, i) for i in range(15)]
        out = cb.detect(bars)
        self.assertTrue(all(v == [] for v in out.values()))


class StatsTests(unittest.TestCase):
    def test_forward_returns(self):
        bars = [_bar(100 - i, 101 - i, 99 - i, 100 - i, i)
                for i in range(10)]
        rows = cb.forward_returns(bars, (2,))
        self.assertAlmostEqual(rows[0][2], (98 / 100) - 1)
        self.assertNotIn(2, rows[8])

    def test_welch_edge_and_t(self):
        sample = [0.02, 0.04]
        baseline = [0.0] * 10
        edge, t = cb.welch(sample, baseline)
        self.assertAlmostEqual(edge, 0.03)
        self.assertAlmostEqual(t, 3.0, places=5)

    def test_welch_degenerate(self):
        edge, t = cb.welch([1.0], [0.0])
        self.assertTrue(edge != edge)  # nan
        self.assertTrue(t != t)

    def test_build_report_structure(self):
        bars = _downtrend() + [_bar(77.0, 77.3, 68.0, 76.0)]
        report = cb.build_report({"AAA": bars}, (5, 10))
        self.assertEqual(len(report["patterns"]), 14)
        hammer = report["patterns"]["hammer"]
        self.assertGreaterEqual(hammer["hits"], 1)
        self.assertIn("10", hammer["horizons"])
        self.assertIn("bull", hammer["regimes"])


class CacheTests(unittest.TestCase):
    def test_cache_covers(self):
        meta = {"start": "2000-01-01",
                "bars": [[946684800, 1, 2, 0, 1, 0],
                         [1767225600, 1, 2, 0, 1, 0]]}
        start_ts = _md_bars._iso_to_ts("2010-01-01")
        # cached_start 2000 <= 2010, last bar 2026-01-01 >= end-10d
        self.assertTrue(_md_bars._cache_covers(meta, start_ts,
                                               _md_bars._iso_to_ts("2026-01-05")))
        # end too far past last bar -> stale
        self.assertFalse(_md_bars._cache_covers(meta, start_ts,
                                                _md_bars._iso_to_ts("2026-06-01")))
        # requested start earlier than cached start -> refetch
        self.assertFalse(_md_bars._cache_covers(
            meta, _md_bars._iso_to_ts("1999-01-01"),
            _md_bars._iso_to_ts("2026-01-05")))

    def test_cache_covers_missing_start_falls_back(self):
        meta = {"bars": [[_md_bars._iso_to_ts("2000-01-03"), 1, 2, 0, 1, 0],
                         [_md_bars._iso_to_ts("2026-01-02"), 1, 2, 0, 1, 0]]}
        # no "start" key: falls back to first bar ts; 2000-01-03 >
        # requested 2000-01-01 -> not covered (forces one refetch)
        self.assertFalse(_md_bars._cache_covers(
            meta, _md_bars._iso_to_ts("2000-01-01"),
            _md_bars._iso_to_ts("2026-01-05")))

    def test_chart_url_quotes_symbol(self):
        url = _md_bars._chart_url("PTT.BK", 0, 100)
        self.assertIn("/chart/PTT.BK?", url)
        self.assertIn("interval=1d", url)


if __name__ == "__main__":
    unittest.main()
