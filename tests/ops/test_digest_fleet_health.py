"""fleet-health digest source coverage.

Regression pin: jobruns.fetch_runs strips the parsed instant (_ts)
from returned envelopes — the source must re-derive it from
ts_end/ts_start or every job-run section (BROKEN/RECOVERED/FLAKY,
daily buckets, partial rollup) silently renders empty while the
timer-timeline and failed-units sections keep working. First live run
2026-12-22 sent a digest whose job-runs half was empty for exactly
this reason.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

_spec = importlib.util.spec_from_file_location(
    "fleet_health", REPO / "scripts/ops/digest_sources/fleet_health.py")
fh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fh)

NOW = datetime(2026, 12, 22, 12, 0,
               tzinfo=timezone(timedelta(hours=7)))


def _env(job="j1", host="h1", rc=0, result="success",
         ts="2026-12-22T10:00:00+07:00"):
    return {"kind": "job-run", "job_id": job, "host": host,
            "unit": f"{job}.service", "ts_start": ts, "ts_end": ts,
            "duration_s": 1.0, "rc": rc, "service_result": result,
            "metrics": {}}


def _prepare(monkeypatch, runs, now=NOW):
    # real fetch_runs output carries no _ts — only ts_start/ts_end
    monkeypatch.setattr(fh.jobruns, "fetch_runs",
                        lambda **kw: [dict(e) for e in runs])
    monkeypatch.setattr(fh, "fetch_timer_rollup",
                        lambda: ({}, "2026-12-22T05:00:00+00:00", None))
    monkeypatch.setattr(fh, "local_failed_units", lambda: [])
    state = {}
    fh.prepare(now, state, dry_run=True)
    return state


def test_fetch_strips_ts_source_reattaches(monkeypatch):
    state = _prepare(monkeypatch, [
        _env(rc=0, ts="2026-12-20T13:00:00+07:00"),   # edge date -> skip
        _env(rc=0, ts="2026-12-21T10:00:00+07:00"),   # complete -> daily
        _env(rc=0, ts="2026-12-22T09:00:00+07:00"),   # today -> partial
        _env(rc=1, result="exit-code",
             ts="2026-12-22T11:00:00+07:00"),
    ])
    runs = state["_runs"]
    assert len(runs) == 4
    assert all(e["_ts"] is not None for e in runs)
    # the complete interior date lands in the persisted daily bucket;
    # the partially-covered edge date keeps no bucket
    assert state["daily"]["2026-12-21"]["runs"] == 1
    assert "2026-12-20" not in state["daily"]
    assert state["partial"]["runs"] == 2
    assert state["partial"]["failures"] == 1


def test_truncated_fetch_edge_date_not_bucketed(monkeypatch):
    # fetch_runs keeps the NEWEST MAX_PAGES docs — when the window
    # overflows, the oldest fetched DATE is partially covered and must
    # not trigger a bucket rebuild (same rule as the since-edge).
    state = _prepare(monkeypatch, [
        _env(rc=0, ts="2026-12-21T10:00:00+07:00"),   # oldest fetched
        _env(rc=0, ts="2026-12-22T09:00:00+07:00"),   # today -> partial
    ])
    assert "2026-12-21" not in (state.get("daily") or {})
    assert state["partial"]["runs"] == 1


def test_render_day_shows_broken_recovered(monkeypatch):
    state = _prepare(monkeypatch, [
        _env(rc=0, ts="2026-12-22T08:00:00+07:00"),
        _env(rc=1, result="exit-code", ts="2026-12-22T09:00:00+07:00"),
        _env(rc=0, ts="2026-12-22T10:00:00+07:00"),   # fail -> ok = recovered
        _env(job="j2", host="h2", rc=2, result="exit-code",
             ts="2026-12-22T11:00:00+07:00"),          # latest failed = broken
    ])
    title, body, n = fh._render_day(NOW, state)
    assert "h1/j1" in body and "RECOVERED" in body
    assert "h2/j2" in body and "BROKEN" in body
    assert n > 0
    # the empty-window line must NOT appear when runs exist
    assert "No job-run envelopes" not in body


def test_render_day_empty_window_without_runs(monkeypatch):
    state = _prepare(monkeypatch, [])
    title, body, n = fh._render_day(NOW, state)
    assert "No job-run envelopes" in body
