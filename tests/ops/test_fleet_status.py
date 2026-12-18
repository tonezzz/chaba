"""Tests for scripts/chaba/fleet-status.py — the jobs-section age
classification (chronic / new / aging) and grouped rendering added
for card fleet-jobs-chronic-failure-triage."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "chaba" / "fleet-status.py"

spec = importlib.util.spec_from_file_location("fleet_status", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["fleet_status"] = mod
spec.loader.exec_module(mod)


def failing_job(jid="demo", host="con01", consec=3, age_h=None,
                first_seen="", reasons=None, last_error=""):
    fs = first_seen
    if fs == "" and age_h is not None:
        fs = (datetime.now(timezone.utc) - timedelta(hours=age_h)
              ).isoformat(timespec="seconds")
    return {"id": jid, "host": host,
            "reasons": reasons or ["consecutive-failures:3"],
            "consec": consec, "attempts": 10,
            "last_error": last_error, "first_seen": fs}


def jhs_row(host, failing, n_jobs=20):
    return {"host": host, "doc": {"last_run": "2026-12-18T07:23:00+07:00"},
            "failing": failing, "n_jobs": n_jobs}


def render_jobs(failing_by_host):
    jhs = [jhs_row(hk, fl) for hk, fl in failing_by_host.items()]
    return mod.render(jhs, {"err": "dark"}, {"err": "dark"},
                      {"missing": True}, vitals=[], forecast={}, hb={})


class AgeClassification(unittest.TestCase):
    def test_consec_threshold_is_chronic_regardless_of_age(self):
        f = failing_job(consec=mod.CHRONIC_CONSEC, age_h=2)
        self.assertEqual(mod.job_age_class(f), "chronic")

    def test_old_first_seen_is_chronic(self):
        f = failing_job(consec=3, age_h=mod.CHRONIC_AGE_H + 24)
        self.assertEqual(mod.job_age_class(f), "chronic")

    def test_under_24h_is_new(self):
        f = failing_job(consec=3, age_h=5)
        self.assertEqual(mod.job_age_class(f), "new")

    def test_middle_aged_is_aging(self):
        f = failing_job(consec=3, age_h=72)
        self.assertEqual(mod.job_age_class(f), "aging")

    def test_unknown_age_is_not_new(self):
        f = failing_job(consec=3, first_seen="")
        self.assertEqual(mod.job_age_class(f), "aging")

    def test_garbage_first_seen_is_not_new(self):
        f = failing_job(consec=3, first_seen="not-a-date")
        self.assertEqual(mod.job_age_class(f), "aging")


class GroupedRender(unittest.TestCase):
    def test_chronic_group_stands_out_first(self):
        text = render_jobs({"con01": [
            failing_job("doc-mirror", consec=32, age_h=200),
            failing_job("tmp-reaper", consec=6, age_h=5),
            failing_job("mid-job", consec=3, age_h=72),
        ]})
        self.assertIn("!! chronic (1)", text)
        self.assertIn("job-chronic-<job>-<host>", text)
        self.assertIn("new (<24h) (1)", text)
        self.assertIn("aging (", text)
        # chronic section precedes new precedes aging
        self.assertLess(text.index("!! chronic"),
                        text.index("new (<24h)"))
        self.assertLess(text.index("new (<24h)"),
                        text.index("aging ("))
        # chronic line carries the !! marker and the job id
        ch_line = next(l for l in text.splitlines()
                       if "doc-mirror@con01" in l)
        self.assertIn("!!", ch_line)
        self.assertIn("consec=32", ch_line)
        self.assertIn("since", ch_line)

    def test_chronic_sorted_worst_first(self):
        text = render_jobs({"con01": [
            failing_job("low-chronic", consec=21, age_h=300),
            failing_job("high-chronic", consec=40, age_h=100),
        ]})
        self.assertLess(text.index("high-chronic@con01"),
                        text.index("low-chronic@con01"))

    def test_all_green_still_renders_head(self):
        text = render_jobs({"con01": []})
        self.assertIn("- jobs: 0 failing", text)
        self.assertIn("all green", text)

    def test_chronic_cap_overflow_line(self):
        jobs = [failing_job(f"chronic-{i:02d}", consec=30 - i,
                            age_h=200)
                for i in range(mod.MAX_CHRONIC_LINES + 3)]
        text = render_jobs({"con01": jobs})
        self.assertIn("…+3 more chronic", text)


if __name__ == "__main__":
    unittest.main()
