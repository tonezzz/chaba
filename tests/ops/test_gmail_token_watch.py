"""Unit tests for gmail-token-watch — verdict legs of evaluate().

The watch exists to catch the 7-day Testing-mode refresh-token fuse
BEFORE consumers fail: dead probe -> alert, >5d blind -> alert,
>5d consent age -> warn, fresh grant -> green. evaluate() is pure so
these fixtures need no network or token file.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "gmail-token-watch.py"

spec = importlib.util.spec_from_file_location("gmail_token_watch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["gmail_token_watch"] = mod
spec.loader.exec_module(mod)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def meta(fp="aaaa1111", consent_at="2026-12-17T10:00:00+00:00",
         present=True, err=None):
    return {"present": present, "fp": fp if present else None,
            "consent_at": consent_at if present else None,
            "mtime": 0.0, "err": err}


def probe(status, m=None, detail=None):
    return {"status": status, "detail": detail or {}, "meta": m or meta()}


def conds(findings):
    return {c for c, _, _ in findings}


class VerdictLegs(unittest.TestCase):
    def test_dead_token_alerts(self):
        f, _ = mod.evaluate(probe("dead"), {}, NOW)
        self.assertEqual(conds(f), {"token-dead"})
        self.assertEqual(f[0][1], "high")

    def test_missing_file_alerts(self):
        m = meta(present=False, consent_at=None, err="missing-file")
        f, _ = mod.evaluate(probe("error", m), {}, NOW)
        self.assertEqual(conds(f), {"token-missing"})

    def test_malformed_file_alerts(self):
        m = meta(err="missing-field:refresh_token")
        f, _ = mod.evaluate(probe("error", m), {}, NOW)
        self.assertEqual(conds(f), {"token-malformed"})

    def test_fresh_ok_is_green(self):
        f, upd = mod.evaluate(probe("ok"), {}, NOW)
        self.assertEqual(f, [])
        self.assertIn("last_ok_at", upd)
        self.assertEqual(upd["token_fp"], "aaaa1111")

    def test_old_consent_warns_before_fuse(self):
        m = meta(consent_at="2026-12-10T10:00:00+00:00")  # ~8d old
        f, _ = mod.evaluate(probe("ok", m), {}, NOW)
        self.assertEqual(conds(f), {"token-age"})
        self.assertEqual(f[0][1], "medium")

    def test_transient_error_recent_ok_stays_quiet(self):
        st = {"last_ok_at": "2026-12-17T00:00:00+00:00"}
        f, upd = mod.evaluate(probe("error"), st, NOW)
        self.assertEqual(f, [])
        self.assertNotIn("last_ok_at", upd)  # failed probe doesn't refresh it

    def test_blind_window_alerts(self):
        st = {"last_ok_at": "2026-12-10T00:00:00+00:00"}  # 8d blind
        f, _ = mod.evaluate(
            probe("error", meta(consent_at="2026-12-01T00:00:00+00:00")),
            st, NOW)
        self.assertEqual(conds(f), {"blind-window"})
        self.assertEqual(f[0][1], "high")

    def test_blind_recovery_warns_once(self):
        st = {"last_ok_at": "2026-12-10T00:00:00+00:00",
              "token_fp": "aaaa1111"}
        m = meta(consent_at="2026-12-01T00:00:00+00:00")
        f, _ = mod.evaluate(probe("ok", m), st, NOW)
        self.assertIn("blind-recovered", conds(f))

    def test_new_grant_reanchors_blind_window(self):
        # Token file was re-consented (new fp) 1d ago; last_ok is stale.
        # Blind must measure from the NEW consent, not the old grant's
        # last success — otherwise every re-consent false-alerts.
        st = {"last_ok_at": "2026-12-01T00:00:00+00:00",
              "token_fp": "old9999",
              "grants": {"old9999": {"consent_at": "2026-11-20T00:00:00+00:00"}}}
        m = meta(fp="bbbb2222", consent_at="2026-12-17T00:00:00+00:00")
        f, upd = mod.evaluate(probe("error", m), st, NOW)
        self.assertNotIn("blind-window", conds(f))
        # and the new fp's consent got recorded for next run
        self.assertIn("bbbb2222", (upd.get("grants") or {}))

    def test_known_fp_keeps_recorded_consent(self):
        # secrets-converge rewrote the file (new mtime) but fp is known —
        # consent_at must stay the first-seen value, not the fresh mtime.
        st = {"grants": {"aaaa1111": {
            "consent_at": "2026-12-10T00:00:00+00:00"}}}
        m = meta(consent_at="2026-12-18T00:00:00+00:00")  # rewritten mtime
        f, _ = mod.evaluate(probe("ok", m), st, NOW)
        self.assertIn("token-age", conds(f))  # still ~8d, not ~0d

    def test_profile_reject_is_scope_warn(self):
        f, _ = mod.evaluate(
            probe("warn", detail={"profile_http": 403}), {}, NOW)
        self.assertEqual(conds(f), {"token-scope"})


class ServicePresets(unittest.TestCase):
    """GMAIL_WATCH_SERVICE=calendar re-points every default at the
    calendar grant (card gmail-auth-health-timer) — the module reads
    env at import, so reload it under the env."""

    def _load(self, env):
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            spec = importlib.util.spec_from_file_location(
                "gtw_" + env["GMAIL_WATCH_SERVICE"], SCRIPT)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_calendar_preset_defaults(self):
        m = self._load({"GMAIL_WATCH_SERVICE": "calendar"})
        self.assertEqual(m.SERVICE, "calendar")
        self.assertEqual(m.WATCH_NAME, "google-calendar-token-watch")
        self.assertEqual(m.LABEL, "Google Calendar OAuth token freshness")
        self.assertIn("ada-google-calendar-token.json",
                      str(m.TOKEN_FILE))
        self.assertIn("google-calendar-token-watch.json", str(m.STATE))
        self.assertIn("google-calendar-token-watch.off", str(m.OFF_PATH))
        self.assertIn("calendar/v3", m.PROFILE_URL)
        self.assertIn("google-calendar-auth.py", m.AUTH_SCRIPT)
        self.assertIn("google-calendar", m.TAGS)

    def test_gmail_preset_unchanged(self):
        m = self._load({"GMAIL_WATCH_SERVICE": "gmail"})
        self.assertEqual(m.WATCH_NAME, "gmail-token-watch")
        self.assertIn("ada-gmail-token.json", str(m.TOKEN_FILE))
        self.assertIn("gmail-token-watch.json", str(m.STATE))
        self.assertIn("gmail/v1", m.PROFILE_URL)

    def test_calendar_dead_text_names_calendar_auth(self):
        m = self._load({"GMAIL_WATCH_SERVICE": "calendar"})
        f, _ = m.evaluate(probe("dead"), {}, NOW)
        self.assertEqual(conds(f), {"token-dead"})
        self.assertIn("google-calendar-token-watch@", f[0][2])
        self.assertIn("google-calendar-auth.py", f[0][2])
        self.assertIn("calendar consumers failing", f[0][2])


if __name__ == "__main__":
    unittest.main()
