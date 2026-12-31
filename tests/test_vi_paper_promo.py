"""vi-paper auto-promotion delta (card ...-819572 / OPS-2409 follow-up).

Synthetic-ledger coverage: forced promote-candidate criteria ->
auto-selector swap, kill-switch, best-by-Sharpe pick, and the
3-channel notification dry-run (VI_PAPER_NOTIFY_DRYRUN=1 — payloads
printed, nothing sent, NOT a real promotion). No network.
"""

from __future__ import annotations

import importlib.util
import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "trading" / "vi" / "vi-paper.py"

spec = importlib.util.spec_from_file_location("vi_paper", SCRIPT)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

TODAY = "2026-12-14"
DATES = ["2025-09-15", "2025-12-15", "2026-03-16", "2026-06-15",
         "2026-09-15"]


def _cum(rets):
    nav = 1.0
    out = []
    for r in rets:
        nav *= 1.0 + r
        out.append(round(nav - 1.0, 6))
    return out


def _ledger():
    """5 refreshes; live +2%/qtr flat (zero-variance -> live Sharpe
    None, so any variant Sharpe is 'not worse'). v1-top6 and v3-top6
    both beat live every quarter -> both promote-candidates; v3-top6
    has the higher Sharpe and must win the single promotion slot."""
    live_rets = [0.02] * 5
    v1_rets = [0.030, 0.025, 0.035, 0.030, 0.030]
    v3_rets = [0.026, 0.024, 0.027, 0.025, 0.026]
    live_cum = _cum(live_rets)
    periods = []
    for i, d in enumerate(DATES):
        p = {
            "date": d,
            "port_ret": live_rets[i],
            "cum_ret": live_cum[i],
            "nav_post": round(1_000_000 * (1 + live_cum[i]), 2),
            "shadow": {},
        }
        for vid, rets, cum in (("v1-top6", v1_rets, _cum(v1_rets)),
                               ("v3-top6", v3_rets, _cum(v3_rets))):
            p["shadow"][vid] = {
                "period_ret": rets[i], "cum_ret": cum[i],
                "nav": round(1_000_000 * (1 + cum[i]), 2)}
        periods.append(p)
    return {"nav0": 1_000_000.0, "cash": 0.0, "positions": {},
            "shadow": {}, "periods": periods, "scores": {},
            "kill": {"status": "alive"}}


class TestAutoPromote(unittest.TestCase):
    def test_forced_criteria_pick_best_sharpe(self):
        ledger = _ledger()
        promo = vp.promotion_review(ledger)
        self.assertEqual(
            promo["variants"]["v1-top6"]["recommendation"],
            "promote-candidate")
        self.assertEqual(
            promo["variants"]["v3-top6"]["recommendation"],
            "promote-candidate")
        # best by risk-adjusted return -> v3-top6 ( steadier series )
        self.assertGreater(
            promo["variants"]["v3-top6"]["sharpe"],
            promo["variants"]["v1-top6"]["sharpe"])
        self.assertEqual(vp.pick_promotion_candidate(promo), "v3-top6")

    def test_apply_swaps_selector_and_emits_event(self):
        ledger = _ledger()
        promo = vp.promotion_review(ledger)
        ev = vp.apply_auto_promotion(ledger, promo, TODAY)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["type"], "promote")
        self.assertEqual(ev["variant"], "v3-top6")
        self.assertEqual(ev["from_selector"], "v1")
        self.assertEqual(ledger["live_selector"], "v3-top6")
        self.assertEqual(vp.live_selector_spec(ledger)["id"], "v3-top6")
        # already-live -> no duplicate event
        self.assertIsNone(
            vp.apply_auto_promotion(ledger, promo, TODAY))

    def test_kill_switch_env(self):
        ledger = _ledger()
        promo = vp.promotion_review(ledger)
        old = os.environ.get("VI_AUTO_PROMOTE")
        os.environ["VI_AUTO_PROMOTE"] = "0"
        try:
            self.assertFalse(vp.auto_promote_enabled())
            self.assertIsNone(
                vp.apply_auto_promotion(ledger, promo, TODAY))
            self.assertNotIn("live_selector", ledger)
        finally:
            if old is None:
                os.environ.pop("VI_AUTO_PROMOTE", None)
            else:
                os.environ["VI_AUTO_PROMOTE"] = old

    def test_kill_switch_constant(self):
        ledger = _ledger()
        promo = vp.promotion_review(ledger)
        old = vp.AUTO_PROMOTE
        vp.AUTO_PROMOTE = False
        try:
            self.assertIsNone(
                vp.apply_auto_promotion(ledger, promo, TODAY))
        finally:
            vp.AUTO_PROMOTE = old

    def test_no_candidate_no_event(self):
        ledger = _ledger()
        for p in ledger["periods"]:
            for s in (p.get("shadow") or {}).values():
                s["period_ret"] = -0.05     # variant trails live
        promo = vp.promotion_review(ledger)
        self.assertIsNone(vp.pick_promotion_candidate(promo))
        self.assertIsNone(
            vp.apply_auto_promotion(ledger, promo, TODAY))


class TestNotifyDryRun(unittest.TestCase):
    """DONE-WHEN: forced-criteria dry-run emits all 3 notification
    channels — unit-level check, NOT a real promotion."""

    def _event(self):
        ledger = _ledger()
        promo = vp.promotion_review(ledger)
        return vp.apply_auto_promotion(ledger, promo, TODAY)

    def test_all_three_channels_emit(self):
        ev = self._event()
        self.assertIsNotNone(ev)
        old = os.environ.get("VI_PAPER_NOTIFY_DRYRUN")
        os.environ["VI_PAPER_NOTIFY_DRYRUN"] = "1"
        try:
            err = io.StringIO()
            with redirect_stderr(err):
                results = vp.emit_promotion_events([ev], TODAY)
        finally:
            if old is None:
                os.environ.pop("VI_PAPER_NOTIFY_DRYRUN", None)
            else:
                os.environ["VI_PAPER_NOTIFY_DRYRUN"] = old
        out = err.getvalue()
        # channel (a): telegram payload printed
        self.assertIn("[notify-dry-run] telegram:", out)
        self.assertIn("AUTO-PROMOTION", out)
        # channel (b): card comms on BOTH cards
        for cid in vp.PROMO_NOTIFY_CARDS:
            self.assertIn(f"[notify-dry-run] card {cid}:", out)
        # every push channel reported ok
        self.assertEqual(len(results), 1 + len(vp.PROMO_NOTIFY_CARDS))
        self.assertTrue(all(r["ok"] for r in results))
        # content requirements: variant, numbers vs live v1, effective
        # date, exact rollback command
        for needle in ("v3-top6", "cum gap vs live v1",
                       TODAY, vp.ROLLBACK_CMD,
                       "selector v1"):
            self.assertIn(needle, out)
        # channel (c): report section
        md = "\n".join(vp.promotion_event_md_lines([ev]))
        self.assertIn("## Promotion event", md)
        self.assertIn("AUTO-PROMOTED v3-top6", md)
        self.assertIn(vp.ROLLBACK_CMD, md)

    def test_retire_event_notifies_too(self):
        ev = {"type": "retire", "variant": "scorer-v2",
              "desc": "test", "at": TODAY,
              "tracked_refreshes": 5, "comparison_quarters": 5,
              "quarter_wins": 1, "window_quarters": 4,
              "cum_gap_pp": -20.0, "sharpe": 0.1,
              "live_sharpe": 0.4}
        old = os.environ.get("VI_PAPER_NOTIFY_DRYRUN")
        os.environ["VI_PAPER_NOTIFY_DRYRUN"] = "1"
        try:
            err = io.StringIO()
            with redirect_stderr(err):
                results = vp.emit_promotion_events([ev], TODAY)
        finally:
            if old is None:
                os.environ.pop("VI_PAPER_NOTIFY_DRYRUN", None)
            else:
                os.environ["VI_PAPER_NOTIFY_DRYRUN"] = old
        self.assertTrue(all(r["ok"] for r in results))
        self.assertIn("RETIRED", err.getvalue())

    def test_non_event_is_silent(self):
        results = vp.emit_promotion_events([], TODAY)
        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
