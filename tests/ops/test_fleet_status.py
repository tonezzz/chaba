"""Tests for scripts/chaba/fleet-status.py — the jobs-section age
classification (chronic / new / aging) and grouped rendering added
for card fleet-jobs-chronic-failure-triage, plus the mddb store-size
line added for card fleet-vitals-mddb-collection-growth."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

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


class _FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class CollectMddb(unittest.TestCase):
    def test_collects_database_size_per_store(self):
        sizes = {11023: 8 * mod.GIB, 11026: 9 * mod.GIB, 11027: 25 * mod.GIB}

        def fake_urlopen(req, timeout=None):
            port = int(req.full_url.rsplit(":", 1)[1].split("/")[0])
            if port == 11026:
                raise OSError("refused")
            return _FakeResp({"databaseSize": sizes[port]})

        orig = urllib.request.urlopen
        urllib.request.urlopen = fake_urlopen
        try:
            rows = {r["name"]: r for r in mod.collect_mddb()}
        finally:
            urllib.request.urlopen = orig
        self.assertEqual(rows["mddb"]["bytes"], 8 * mod.GIB)
        self.assertEqual(rows["cms"]["bytes"], 25 * mod.GIB)
        self.assertIn("err", rows["ops"])  # fail-soft, never raises


class MddbGrowth(unittest.TestCase):
    def _snap(self, days_sizes):
        """days_sizes: {store: [bytes oldest->newest]} -> temp jsonl."""
        d = Path(tempfile.mkdtemp())
        snap = d / "fleet-vitals.jsonl"
        now = datetime.now(mod.ICT)
        n = max(len(v) for v in days_sizes.values())
        lines = []
        for i in range(n):
            ts = (now - timedelta(days=n - 1 - i)).isoformat(
                timespec="seconds")
            m = {k: v[i] for k, v in days_sizes.items() if i < len(v)}
            lines.append(json.dumps({"at": ts, "v": {}, "m": m}))
        snap.write_text("\n".join(lines) + "\n")
        return snap

    def test_week_rate_from_daily_snapshots(self):
        g = 1024 ** 3
        old = mod.VITALS_SNAP
        try:
            mod.VITALS_SNAP = self._snap(
                {"cms": [int((10 + 2 * i) * g) for i in range(8)]})
            growth = mod.mddb_growth()
        finally:
            mod.VITALS_SNAP = old
        # +2G/day -> +14G/wk on a ~24G base
        self.assertAlmostEqual(growth["cms"]["week_gib"], 14.0, places=3)
        self.assertGreater(growth["cms"]["week_pct"], 20)

    def test_single_snapshot_yields_no_rate(self):
        g = 1024 ** 3
        old = mod.VITALS_SNAP
        try:
            mod.VITALS_SNAP = self._snap({"cms": [int(20 * g)]})
            self.assertEqual(mod.mddb_growth(), {})
        finally:
            mod.VITALS_SNAP = old

    def test_missing_snapshot_file_yields_empty(self):
        old = mod.VITALS_SNAP
        try:
            mod.VITALS_SNAP = Path(tempfile.mkdtemp()) / "none.jsonl"
            self.assertEqual(mod.mddb_growth(), {})
        finally:
            mod.VITALS_SNAP = old


class MddbRender(unittest.TestCase):
    MDDB = [{"name": "mddb", "bytes": int(7.5 * 1024 ** 3)},
            {"name": "ops", "bytes": int(8 * 1024 ** 3)},
            {"name": "cms", "bytes": int(24 * 1024 ** 3)}]

    def _render(self, growth):
        return mod.render([], {"err": "x"}, {"err": "x"}, {"missing": True},
                          vitals=[], forecast={}, hb={},
                          mddb=self.MDDB, mddb_growth=growth)

    def test_line_renders_sizes_sorted_desc(self):
        text = self._render({})
        self.assertIn("- mddb: cms 24G ops 8G mddb 7.5G", text)

    def test_growth_annotation_and_warn(self):
        growth = {"cms": {"week_gib": 14.0, "week_pct": 58.0},
                  "ops": {"week_gib": 0.2, "week_pct": 2.0}}
        text = self._render(growth)
        self.assertIn("cms 24G (+14G/wk!)", text)
        self.assertIn("! mddb growth warn: cms +14.0G/wk (58%/wk)",
                      text)
        # below-threshold growth annotates without '!' or warn line
        self.assertIn("ops 8G", text)
        self.assertNotIn("ops +", text.split("- mddb:")[1]
                         .splitlines()[0])

    def test_pct_threshold_alone_trips(self):
        growth = {"mddb": {"week_gib": 1.6, "week_pct": 25.0}}
        text = self._render(growth)
        self.assertIn("mddb 7.5G (+2G/wk!)", text)
        self.assertIn("! mddb growth warn: mddb +1.6G/wk (25%/wk)", text)

    def test_shrink_never_trips(self):
        growth = {"cms": {"week_gib": -14.0, "week_pct": -58.0}}
        text = self._render(growth)
        self.assertIn("cms 24G (-14G/wk)", text)
        self.assertNotIn("mddb growth warn", text)

    def test_unreachable_renders_note(self):
        text = mod.render([], {"err": "x"}, {"err": "x"},
                          {"missing": True}, vitals=[], forecast={},
                          hb={}, mddb=[{"name": "cms",
                                        "err": "TimeoutError: x"}])
        self.assertIn("- mddb: unreachable", text)


class VitalsOnly(unittest.TestCase):
    """--vitals-only lane (card fleet-dock-vitals-fresher-than-daily):
    probes + snapshot append only — no render, no heartbeat pulse."""

    def test_records_snapshot_and_exits_zero(self):
        seen = {}

        def fake_record(vitals, mddb=None):
            seen["vitals"] = vitals
            seen["mddb"] = mddb

        vitals = [{"host": "tony-dell", "ok": True, "load": 0.5}]
        mddb = [{"name": "cms", "bytes": 1}]
        with mock.patch.object(mod, "collect_vitals",
                               return_value=vitals), \
             mock.patch.object(mod, "collect_mddb",
                               return_value=mddb), \
             mock.patch.object(mod, "record_vitals_snapshot",
                               side_effect=fake_record):
            rc = mod.vitals_only()
        self.assertEqual(rc, 0)
        self.assertIs(seen["vitals"], vitals)
        self.assertIs(seen["mddb"], mddb)

    def test_all_hosts_dark_exits_one(self):
        with mock.patch.object(mod, "collect_vitals", return_value=[]), \
             mock.patch.object(mod, "collect_mddb", return_value=[]), \
             mock.patch.object(mod, "record_vitals_snapshot") as rec:
            rc = mod.vitals_only()
        self.assertEqual(rc, 1)
        rec.assert_called_once()  # still appends (mddb-only line is data)


if __name__ == "__main__":
    unittest.main()
