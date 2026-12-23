"""trend-donchian-index live signal adapter (card
trading-trendline-live-signal-adapters / OPS-2764).

Synthetic coverage only — no repo data, no network:

* sa.donchian_index_signal on synthetic index CSVs — flat->long
  breakout and long->flat breakdown at the last close, trigger
  levels, dist_to_channel, missing-CSV error path.
* dl.plan_trend_donchian_index — ENTER/EXIT/hold render actionable
  (non-passive), all-flat renders 'flat — monitor' (passive by design).
* sa.diff_donchian_index — bootstrap suppresses history, a new
  transition emits a staged event + journal records with outcome.
* sa.alert_text_donchian_index — [SETUP]/[EXIT] card text renders.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
EXP = REPO / "experiments" / "trading-strategy-eval"

spec = importlib.util.spec_from_file_location(
    "daily_loop", EXP / "daily_loop.py")
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)
sa = dl.sa  # shadow_alerts module daily_loop imported

DEFN = {"id": "trend-donchian-index",
        "name": "Trendline God T4 — Donchian Channel Breakout, "
                "index-only variant of T1",
        "primary_horizon": "H2-weeks-to-H3-months"}


def _write_index_csv(data_dir: Path, name: str, close: np.ndarray,
                     start: str = "2025-01-01"):
    dates = pd.bdate_range(start, periods=len(close))
    df = pd.DataFrame({"date": dates, "open": close, "high": close,
                       "low": close, "close": close, "volume": 1})
    df.to_csv(Path(data_dir) / name, index=False)


def _leg(state, close=100.0, as_of="2026-12-18", entry_trig=120.0,
         exit_trig=90.0, trades=None, entry_date=None):
    trades = trades or []
    return {"state": state, "cell": "n120-donchian-low-20",
            "entry_n": 120, "exit_kind": "donchian-low-20", "exit_m": 20,
            "close": close, "as_of": as_of,
            "entry_trigger": entry_trig, "exit_trigger": exit_trig,
            "dist_to_channel": None, "entry_date": entry_date,
            "last_trade": trades[-1] if trades else None,
            "n_trades": len(trades), "trades": trades}


def _sig(as_of="2026-12-18", set100=None):
    """3-leg signal dict; idx-set100 customizable for transition tests."""
    return {"idx-set50": _leg("flat", as_of=as_of,
                              trades=[{"date": "2026-08-25",
                                       "side": "SELL", "px": 1072.92}]),
            "idx-set100": set100 if set100 is not None else _leg(
                "flat", close=2112.55, as_of=as_of,
                entry_trig=2353.44, exit_trig=2074.21,
                trades=[{"date": "2026-08-28", "side": "SELL",
                         "px": 2298.64}]),
            "idx-mai": _leg("flat", close=204.91, as_of=as_of,
                            entry_trig=230.32, exit_trig=204.51)}


class TestDonchianIndexSignal(unittest.TestCase):
    def test_flat_then_breakout_at_last_close(self):
        with tempfile.TemporaryDirectory() as td:
            close = np.full(140, 100.0)
            close[-1] = 150.0  # close > prior-120d high (~100)
            _write_index_csv(Path(td), "set100.csv", close)
            sig = sa.donchian_index_signal(Path(td))
        s = sig["idx-set100"]
        self.assertEqual(s["state"], "long")
        self.assertEqual(s["entry_trigger"], 100.0)
        self.assertEqual(s["exit_trigger"], 100.0)
        self.assertAlmostEqual(s["dist_to_channel"], 0.5)
        self.assertEqual(s["last_trade"]["side"], "BUY")
        self.assertEqual(s["last_trade"]["date"], s["as_of"])
        # missing sibling CSVs degrade to state=None, not a crash
        self.assertIsNone(sig["idx-set50"]["state"])
        self.assertIn("error", sig["idx-set50"])

    def test_long_then_breakdown_at_last_close(self):
        with tempfile.TemporaryDirectory() as td:
            close = np.full(200, 100.0)
            close[130] = 200.0   # breakout mid-series -> long
            close[131:] = 200.0
            close[-1] = 150.0    # close < prior-20d low (200) -> exit
            _write_index_csv(Path(td), "set100.csv", close)
            sig = sa.donchian_index_signal(Path(td))
        s = sig["idx-set100"]
        self.assertEqual(s["state"], "flat")
        self.assertEqual(s["last_trade"]["side"], "SELL")
        self.assertEqual(s["last_trade"]["date"], s["as_of"])
        self.assertEqual(s["exit_trigger"], 200.0)
        self.assertAlmostEqual(s["dist_to_channel"], -0.25)

    def test_overlay_appends_synthetic_bar(self):
        with tempfile.TemporaryDirectory() as td:
            close = np.full(140, 100.0)
            _write_index_csv(Path(td), "set100.csv", close,
                             start="2025-06-02")
            last_date = pd.bdate_range("2025-06-02",
                                       periods=140)[-1].date().isoformat()
            nxt = (pd.Timestamp(last_date)
                   + pd.offsets.BDay()).date().isoformat()
            sig = sa.donchian_index_signal(
                Path(td), overlay={"idx-set100": {"date": nxt,
                                                "close": 150.0}})
        s = sig["idx-set100"]
        self.assertEqual(s["state"], "long")
        self.assertEqual(s["as_of"], nxt)
        self.assertEqual(s["close"], 150.0)


class TestPlanTrendDonchianIndex(unittest.TestCase):
    def _regime(self, legs):
        return {"donchian_index": legs, "set": {}, "mai": {}}

    def test_enter_transition_is_actionable(self):
        legs = {"idx-set50": _leg("flat"),
                "idx-set100": _leg(
                    "long", close=2400.0, entry_trig=2353.44,
                    exit_trig=2074.21, entry_date="2026-12-18",
                    trades=[{"date": "2026-12-18", "side": "BUY",
                             "px": 2400.0}]),
                "idx-mai": _leg("flat")}
        plan = dl.plan_trend_donchian_index(
            DEFN, {}, self._regime(legs), [])
        self.assertIn("ENTER", plan["what"])
        self.assertIn("SET100", plan["what"])
        self.assertFalse(dl._plan_is_passive(plan))
        self.assertIn("donchian_legs", plan["conditioners"])

    def test_long_hold_is_actionable(self):
        legs = {"idx-set50": _leg("flat"),
                "idx-set100": _leg(
                    "long", close=2400.0, entry_trig=2353.44,
                    exit_trig=2074.21, entry_date="2026-11-02",
                    trades=[{"date": "2026-11-02", "side": "BUY",
                             "px": 2300.0}]),
                "idx-mai": _leg("flat")}
        plan = dl.plan_trend_donchian_index(
            DEFN, {}, self._regime(legs), [])
        self.assertIn("LONG SET100", plan["what"])
        self.assertIn("hold", plan["what"])
        self.assertFalse(dl._plan_is_passive(plan))
        self.assertIn("20d low", plan["invalidation"])

    def test_all_flat_is_passive_monitor(self):
        legs = {"idx-set50": _leg("flat"),
                "idx-set100": _leg("flat"),
                "idx-mai": _leg("flat")}
        plan = dl.plan_trend_donchian_index(
            DEFN, {}, self._regime(legs), [])
        self.assertEqual(plan["what"], "flat — monitor")
        self.assertTrue(dl._plan_is_passive(plan))

    def test_exit_only_day_folds_passive(self):
        legs = {"idx-set50": _leg("flat"),
                "idx-set100": _leg(
                    "flat", close=2050.0, entry_trig=2353.44,
                    exit_trig=2074.21,
                    trades=[{"date": "2026-12-17", "side": "BUY",
                             "px": 2300.0},
                            {"date": "2026-12-18", "side": "SELL",
                             "px": 2050.0}]),
                "idx-mai": _leg("flat")}
        plan = dl.plan_trend_donchian_index(
            DEFN, {}, self._regime(legs), [])
        self.assertIn("EXIT", plan["what"])
        self.assertIn("flat", plan["what"])
        self.assertTrue(dl._plan_is_passive(plan))

    def test_missing_signal_degrades(self):
        plan = dl.plan_trend_donchian_index(DEFN, {}, {"set": {}}, [])
        self.assertIn("unavailable", plan["what"])


class TestDiffDonchianIndex(unittest.TestCase):
    def test_bootstrap_suppresses_history_then_exit_emits(self):
        buy = {"date": "2026-12-18", "side": "BUY", "px": 2400.0}
        sell = {"date": "2026-12-19", "side": "SELL", "px": 2300.0}
        # day 1: idx-set100 already long (engine trade today) ->
        # bootstrap marks seen, opens episode, emits nothing
        sig1 = _sig(set100=_leg(
            "long", close=2400.0, entry_trig=2353.44, exit_trig=2074.21,
            entry_date="2026-12-18", trades=[buy]))
        st, events, journal = {}, [], []
        sa.diff_donchian_index(DEFN, sig1, st, events, journal)
        self.assertEqual(events, [])
        self.assertEqual(len(journal), 1)
        self.assertEqual(journal[0]["kind"], "entry")
        self.assertEqual(journal[0]["ticker"], "SET100")
        self.assertTrue(journal[0]["detail"].get("bootstrap"))
        self.assertIn("idx-set100:2026-12-18:BUY", st["trades_seen"])
        self.assertEqual(st["legs"]["idx-set100"]["state"], "long")

        # day 2: SELL transition -> one staged exit event + journal
        sig2 = _sig(as_of="2026-12-19", set100=_leg(
            "flat", close=2300.0, entry_trig=2353.44, exit_trig=2074.21,
            trades=[buy, sell]))
        events2, journal2 = [], []
        sa.diff_donchian_index(DEFN, sig2, st, events2, journal2)
        self.assertEqual([e["kind"] for e in events2],
                         ["donchian-exit"])
        ev = events2[0]
        self.assertEqual(ev["ticker"], "SET100")
        self.assertEqual(ev["leg"], "idx-set100")
        self.assertEqual(ev["trade"]["date"], sell["date"])
        self.assertEqual(ev["trade"]["side"], "SELL")
        self.assertIn("pnl_pct", ev["trade"])  # outcome enriched
        exits = [r for r in journal2 if r["kind"] == "exit"]
        self.assertEqual(len(exits), 1)
        self.assertEqual(exits[0]["journal_id"], journal[0]["journal_id"])
        net = exits[0]["outcome"]["actual_net_return_pct"]
        self.assertIsNotNone(net)
        self.assertLess(net, 0)
        # staged card renders the EXIT shape
        ev["card_text"] = sa.alert_text_donchian_index(DEFN, ev)
        self.assertIn("[EXIT]", ev["card_text"])
        self.assertIn("SET100", ev["card_text"])

        # day 3: same state, no new trades -> silence
        events3, journal3 = [], []
        sa.diff_donchian_index(DEFN, sig2, st, events3, journal3)
        self.assertEqual(events3, [])
        self.assertEqual(journal3, [])

    def test_entry_event_card_text(self):
        ev = {"kind": "donchian-entry",
              "strategy_id": "trend-donchian-index",
              "as_of": "2026-12-18", "ticker": "SET100",
              "leg": "idx-set100",
              "trade": {"date": "2026-12-18", "side": "BUY",
                        "px": 2400.0},
              "signal": {"cell": "n120-donchian-low-20", "entry_n": 120,
                         "exit_m": 20, "entry_trigger": 2353.44,
                         "exit_trigger": 2074.21}}
        text = sa.alert_text_donchian_index(DEFN, ev)
        self.assertIn("[SETUP]", text)
        self.assertIn("120-day closing high 2353.44", text)
        self.assertIn("20-day closing low 2074.21", text)


if __name__ == "__main__":
    unittest.main()
