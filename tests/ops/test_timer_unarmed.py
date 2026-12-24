"""Unarmed-timer (OnUnitActiveSec monotonic wedge) detection tests.

Card elapsed-timer-blind-spot-onunitactivesec-a847f9 (2026-12-24):
ada-flood-news.timer on con01 sat active(elapsed)/Trigger:n/a for 2d —
systemd does not persist monotonic timer elapses across unit
re-render/daemon-reload, and every health surface read it as
enabled+active. The collector (timer-timeline-update.py) must classify
it 'unarmed' and persist the fields timer-sentinel needs; the sentinel
must fire timer-alert-* on it.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ttu = _load("timer_timeline_update",
            REPO / "scripts" / "ada" / "timer-timeline-update.py")
sent = _load("timer_sentinel", REPO / "scripts" / "ada" / "timer-sentinel.py")

NOW_US = int(datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
             .timestamp() * 1e6)
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
OLD_LAST_US = int((NOW.timestamp() - 7200) * 1e6)   # 2h ago
FRESH_LAST_US = int((NOW.timestamp() - 60) * 1e6)   # 1min ago


def wedged(**over):
    """The ada-flood-news shape: enabled+active recurring timer, no next
    elapse on either clock, service idle, last trigger 2h ago."""
    t = {"enabled": "enabled", "timer_active": "active",
         "svc_active": "inactive", "recur": True,
         "next_us": 0, "next_mono_us": 0,
         "last_us": OLD_LAST_US, "result": "success",
         "failed_now": False, "exit": "0", "exit_mono": 1}
    t.update(over)
    return t


class SystemdValueParsingTest(unittest.TestCase):
    """`systemctl show` prints formatted values, not raw usec — the
    int()-only parse zeroed next_us/last_us fleet-wide until 2026-12-24."""

    def test_ts_us_realtime_string(self):
        us = ttu._ts_us("Fri 2026-12-25 01:52:04 +07")
        self.assertGreater(us, 0)
        # 2026-12-25 01:52:04 +07 == 2026-12-24 18:52:04 UTC
        self.assertEqual(us, int(datetime(2026, 12, 24, 18, 52, 4,
                                          tzinfo=timezone.utc)
                                .timestamp() * 1e6))

    def test_ts_us_unset_and_raw(self):
        for v in ("", "0", "infinity", "n/a", None):
            self.assertEqual(ttu._ts_us(v), 0)
        self.assertEqual(ttu._ts_us("1765000000000000"), 1765000000000000)

    def test_mono_us_span_and_raw(self):
        # '2d 13h 36min 52.734804s' -> (2*86400+13*3600+36*60+52.734804)s
        expect = int((2 * 86400 + 13 * 3600 + 36 * 60 + 52.734804) * 1e6)
        self.assertEqual(
            ttu._mono_us("2d 13h 36min 52.734804s"), expect)
        self.assertEqual(ttu._mono_us("221513021931"), 221513021931)
        for v in ("", "0", "infinity", "n/a"):
            self.assertEqual(ttu._mono_us(v), 0)

    def test_span_sec_units(self):
        self.assertAlmostEqual(ttu._span_sec("90s"), 90.0)
        self.assertAlmostEqual(ttu._span_sec("15min"), 900.0)
        self.assertAlmostEqual(ttu._span_sec("1h 30min"), 5400.0)
        self.assertIsNone(ttu._span_sec("bogus"))


class CollectorUnarmedTest(unittest.TestCase):
    def test_wedged_timer_is_unarmed(self):
        self.assertTrue(ttu._unarmed(wedged(), NOW_US))
        self.assertEqual(ttu.classify(wedged(), NOW_US), "unarmed")

    def test_never_fired_recur_timer_is_unarmed(self):
        self.assertTrue(ttu._unarmed(wedged(last_us=0), NOW_US))

    def test_boot_only_timer_not_unarmed(self):
        # OnBootSec-only timers legitimately have no next elapse after
        # first fire — recur=False must suppress the finding.
        self.assertFalse(ttu._unarmed(wedged(recur=False), NOW_US))
        self.assertNotEqual(ttu.classify(wedged(recur=False), NOW_US),
                            "unarmed")

    def test_monotonic_elapse_present_is_ok(self):
        # every:-job timers elapse on the MONOTONIC clock — a healthy
        # one has next_mono_us set and next_us=0. This is the exact
        # blind spot: realtime-only checks read it as unarmed.
        t = wedged(next_mono_us=123456789)
        self.assertFalse(ttu._unarmed(t, NOW_US))
        self.assertEqual(ttu.classify(t, NOW_US), "ok")

    def test_past_due_monotonic_elapse_is_unarmed(self):
        # A monotonic elapse <= host uptime is past-due — it should have
        # fired already, so a nonzero NextElapseUSecMonotonic does NOT
        # prove armed (stale-value wedge variant).
        t = wedged(next_mono_us=500, mono_now_us=10**12)
        self.assertTrue(ttu._unarmed(t, NOW_US))
        self.assertEqual(ttu.classify(t, NOW_US), "unarmed")

    def test_future_monotonic_elapse_is_ok(self):
        t = wedged(next_mono_us=10**12 + 1, mono_now_us=10**12)
        self.assertFalse(ttu._unarmed(t, NOW_US))

    def test_realtime_elapse_present_is_ok(self):
        t = wedged(next_us=NOW_US + 10**12)
        self.assertFalse(ttu._unarmed(t, NOW_US))

    def test_running_service_transient_not_unarmed(self):
        # oneshot in flight — elapse legitimately unset until
        # deactivation (2026-12-19 idc02 flap precedent)
        self.assertFalse(
            ttu._unarmed(wedged(svc_active="active"), NOW_US))
        self.assertFalse(
            ttu._unarmed(wedged(svc_active="activating"), NOW_US))

    def test_fresh_last_trigger_transient_not_unarmed(self):
        self.assertFalse(
            ttu._unarmed(wedged(last_us=FRESH_LAST_US), NOW_US))

    def test_disabled_or_inactive_timer_not_unarmed(self):
        self.assertFalse(
            ttu._unarmed(wedged(enabled="disabled"), NOW_US))
        self.assertFalse(
            ttu._unarmed(wedged(timer_active="inactive"), NOW_US))

    def test_state_timer_persists_unarmed_fields(self):
        t = wedged()
        t["next_mono"] = "-"
        d = ttu._state_timer(t)
        for k in ("timer_active", "svc_active", "recur",
                  "next_mono_us", "last_us"):
            self.assertIn(k, d)
        self.assertTrue(d["recur"])


class SentinelUnarmedTest(unittest.TestCase):
    def test_wedged_timer_flagged(self):
        self.assertTrue(sent._timer_unarmed(wedged(), NOW))

    def test_monotonic_elapse_suppresses(self):
        self.assertFalse(
            sent._timer_unarmed(wedged(next_mono_us=42), NOW))

    def test_past_due_monotonic_elapse_flagged(self):
        self.assertTrue(sent._timer_unarmed(
            wedged(next_mono_us=500, mono_now_us=10**12), NOW))

    def test_boot_only_and_transients_suppressed(self):
        self.assertFalse(sent._timer_unarmed(wedged(recur=False), NOW))
        self.assertFalse(
            sent._timer_unarmed(wedged(svc_active="active"), NOW))
        self.assertFalse(
            sent._timer_unarmed(wedged(last_us=FRESH_LAST_US), NOW))

    def test_old_state_json_without_new_fields_is_safe(self):
        # pre-change state.json entries lack recur/next_mono_us —
        # must not false-positive before the collector redeploys
        old = {"enabled": "enabled", "result": "success",
               "failed_now": False, "last": "12-20 01:00",
               "last_us": OLD_LAST_US, "next_us": 0, "exit": "0",
               "exit_mono": 5}
        self.assertFalse(sent._timer_unarmed(old, NOW))


if __name__ == "__main__":
    unittest.main()
