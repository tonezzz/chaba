"""vi-us-score --asof PIT regression tests (card
vi-us-asof-pit-completeness, audit docs/reports/edge-exhaust/
vi-score-pit-audit-2026-12-15.md section 6).

Two layers:
  - offline unit tests for bars_window()/pit_mode() — the price leg
    must end at asof+1d because Yahoo chart period2 is EXCLUSIVE at
    day granularity (verified live 2026-12-15).
  - a live AAPL check at asof=2025-06-30: EDGAR fundamentals must not
    see facts filed after that date, and the price must be the
    2025-06-30 close, not today's. Skips cleanly without network.
"""

from __future__ import annotations

import importlib.util
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vs = _load("vi_us_score", "scripts/trading/vi/vi-us-score.py")
ed = _load("vi_us_edgar", "scripts/trading/vi/vi-us-edgar.py")
cb = _load("candle_backtest", "scripts/candle-backtest.py")


class TestBarsWindow(unittest.TestCase):
    def test_live_window_unchanged(self):
        start, end = vs.bars_window(None)
        self.assertEqual(start, vs.BAR_START)
        self.assertEqual(end, datetime.now().strftime("%Y-%m-%d"))

    def test_asof_window_covers_asof(self):
        start, end = vs.bars_window("2025-06-30")
        # end is EXCLUSIVE (period2): asof+1d so the asof day's bar is
        # included; start is ~18mo back so it reaches pre-2025 asofs
        # the old fixed BAR_START=2025-06-01 could not.
        self.assertEqual(end, "2025-07-01")
        self.assertEqual(
            start,
            (datetime.fromisoformat("2025-06-30")
             - timedelta(days=vs.BAR_LOOKBACK_DAYS)).date().isoformat())

    def test_asof_2024_reachable(self):
        # the bug: BAR_START=2025-06-01 made every pre-2025-06 asof
        # price at a window that didn't even cover the asof date.
        start, _ = vs.bars_window("2024-03-15")
        self.assertLess(start, "2024-03-15")


class TestPitMode(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(vs.pit_mode(None), "full_pit")
        self.assertEqual(vs.pit_mode("2025-06-30"),
                         "fundamentals_pit_only")


class TestAaplAsofLive(unittest.TestCase):
    """Live regression: AAPL at asof=2025-06-30 must not see facts
    filed after that date and must price at the 2025-06-30 close."""

    ASOF = "2025-06-30"

    @classmethod
    def setUpClass(cls):
        try:
            cls.fr = ed.fetch_companyfacts("AAPL")
            start, end = vs.bars_window(cls.ASOF)
            cls.bars = cb.fetch_bars(
                "AAPL", start, end,
                cache_dir=vs.DATA_DIR / "bars")
        except Exception as e:  # noqa: BLE001 — no network -> skip
            raise unittest.SkipTest(f"network unavailable: {e}")

    def test_fundamentals_exclude_post_asof_filings(self):
        tag, s, _ = ed.pick(self.fr["facts"], "ni", "USD", 3,
                            asof=self.ASOF)
        self.assertTrue(s)
        # AAPL FY2025 ended 2025-09-27, 10-K filed ~Oct 2025 — after
        # asof. Latest visible annual NI must be FY2024 (end
        # 2024-09-28); anything newer is lookahead.
        self.assertEqual(max(s), "2024-09-28")
        # sanity: the unfiltered series DOES see newer facts, so the
        # assertion above is the filter working, not absent data.
        _, s_now, _ = ed.pick(self.fr["facts"], "ni", "USD", 3)
        self.assertIn("2025-09-27", s_now)

    def test_price_is_asof_close_not_today(self):
        last = self.bars[-1]
        last_date = datetime.fromtimestamp(
            last.t, tz=timezone.utc).date().isoformat()
        self.assertEqual(last_date, self.ASOF)
        # today's close must differ — guards against the old
        # fetch_bars(sym, BAR_START, today) behaviour silently
        # returning.
        today = datetime.now().strftime("%Y-%m-%d")
        if today != self.ASOF:
            bars_now = cb.fetch_bars(
                "AAPL", vs.BAR_START, today,
                cache_dir=vs.DATA_DIR / "bars")
            self.assertNotEqual(round(bars_now[-1].c, 2),
                                round(last.c, 2))


if __name__ == "__main__":
    unittest.main()
