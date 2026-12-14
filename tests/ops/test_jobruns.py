"""job-runs plane coverage (job-run-metadata-rollout-distill phase B/C).

Pins the read side of the emit contract: envelope parsing out of the
MDDB ```json fence, the is_failure verdict rules (rc!=0 always; only
systemd job-run envelopes treat non-success service_result as failure —
ansible-run's service_result is a mode tag), fetch_runs filtering, and
the distill detect() thresholds (rc-streak, slowdown vs median
baseline, expected_alert_exit exemption).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from lib import jobruns  # noqa: E402


def _doc(env: dict) -> dict:
    return {"key": "k", "contentMd": "```json\n" + json.dumps(env)
            + "\n```", "meta": {}}


def _env(job="j1", host="idc02", rc=0, dur=1.0, result="success",
         kind="job-run", ts="2026-12-07T10:00:00+07:00"):
    return {"kind": kind, "job_id": job, "host": host, "unit": f"{job}.service",
            "ts_start": ts, "ts_end": ts, "duration_s": dur, "rc": rc,
            "service_result": result, "metrics": {}}


def test_parse_envelope_fence():
    env = jobruns.parse_envelope(_doc(_env()))
    assert env["job_id"] == "j1" and env["rc"] == 0
    assert env["kind"] == "job-run"


def test_parse_envelope_meta_only_fallback():
    doc = {"contentMd": "not json", "meta": {
        "job_id": ["j2"], "host": ["idc03"], "rc": ["1"],
        "service_result": ["exit-code"], "duration_s": ["3.5"]}}
    env = jobruns.parse_envelope(doc)
    assert env["job_id"] == "j2" and env["rc"] == 1
    assert env["_meta_only"] is True


def test_parse_envelope_rejects_non_jobrun():
    assert jobruns.parse_envelope({"contentMd": "{}", "meta": {}}) is None
    assert jobruns.parse_envelope({"contentMd": "", "meta": {}}) is None


def test_is_failure_rules():
    assert not jobruns.is_failure(_env(rc=0))
    assert jobruns.is_failure(_env(rc=2))
    assert jobruns.is_failure(_env(rc=0, result="timeout"))
    # ansible-run service_result is a mode tag — only rc speaks
    assert not jobruns.is_failure(_env(kind="ansible-run", rc=0,
                                       result="run"))
    assert jobruns.is_failure(_env(kind="ansible-run", rc=2,
                                   result="run"))
    # rc=None + success result is not a failure
    assert not jobruns.is_failure(_env(rc=None))


def test_fetch_runs_filters(monkeypatch):
    docs = [
        _doc(_env(job="a", host="h1", rc=0)),
        _doc(_env(job="b", host="h2", rc=1)),
        _doc(_env(job="a", host="h1", rc=0,
                  ts="2026-12-06T10:00:00+07:00")),
    ]
    monkeypatch.setattr(jobruns, "iter_docs", lambda **k: iter(docs))
    runs = jobruns.fetch_runs(job_id="a")
    assert [e["job_id"] for e in runs] == ["a", "a"]
    # ts-sorted ascending — the older doc first
    assert runs[0]["ts_end"].startswith("2026-12-06")
    runs = jobruns.fetch_runs(host="h2")
    assert len(runs) == 1 and runs[0]["rc"] == 1
    since = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)
    runs = jobruns.fetch_runs(since=since)
    assert len(runs) == 2  # only the two 12-07 docs


def test_fetch_runs_since_sends_server_filter(monkeypatch):
    """since= must reach /v1/search as filter={ts:{gte:<UTC ISO>}} —
    the server-side predicate that keeps windowed fetches off the
    whole-collection materialization (job-run-distill-mddb-scan-fix).
    Non-UTC inputs normalize to UTC; no since -> no filter key."""
    seen = []

    def fake_iter(page=1000, max_pages=40, timeout=60, meta_filter=None):
        seen.append(meta_filter)
        return iter([])

    monkeypatch.setattr(jobruns, "iter_docs", fake_iter)
    # 2026-12-07 03:00 +07:00 == 2026-12-06 20:00 UTC
    since = datetime(2026, 12, 7, 3, 0,
                     tzinfo=timezone(timedelta(hours=7)))
    jobruns.fetch_runs(since=since)
    assert seen[-1] == {"ts": {"gte": "2026-12-06T20:00:00+00:00"}}
    jobruns.fetch_runs(since="2026-12-07T00:00:00+00:00")
    assert seen[-1] == {"ts": {"gte": "2026-12-07T00:00:00+00:00"}}
    jobruns.fetch_runs()
    assert seen[-1] is None


def test_iter_docs_filter_in_search_body(monkeypatch):
    bodies = []

    def fake_post(base, path, payload, timeout=60):
        bodies.append(payload)
        return []

    monkeypatch.setattr(jobruns, "mddb_post", fake_post)
    list(jobruns.iter_docs(meta_filter={"ts": {"gte": "x"}}))
    assert bodies[0]["filter"] == {"ts": {"gte": "x"}}
    list(jobruns.iter_docs())
    assert "filter" not in bodies[1]


# ------------------------------------------------------------- distill
SPEC = importlib.util.spec_from_file_location(
    "job_run_distill", REPO / "scripts/ops/job-run-distill.py")
jrd = importlib.util.module_from_spec(SPEC)
sys.modules["job_run_distill"] = jrd
SPEC.loader.exec_module(jrd)


def _series(job="j1", host="idc02", n=10, dur=10.0, rc=0,
            step_min=60):
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    return [_env(job=job, host=host, rc=rc, dur=dur,
                 ts=(base + timedelta(minutes=step_min * i)).isoformat())
            for i in range(n)]


def test_detect_rc_streak():
    # 8 ok then 3 consecutive fails, strictly increasing ts
    runs = []
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for i in range(11):
        runs.append(_env(rc=0 if i < 8 else 1,
                         ts=(base + timedelta(hours=i)).isoformat()))
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    assert ("j1", "idc02") in f
    assert f[("j1", "idc02")][0]["type"] == "rc-streak"


def test_detect_rc_streak_expected_alert_exit_exempt():
    runs = []
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for i in range(6):
        runs.append(_env(rc=2, ts=(base + timedelta(hours=i)).isoformat()))
    manifest = {("j1", "idc02"): {"expected_alert_exit": True}}
    f = jrd.detect(runs, manifest, 3, 2.0, 5.0, 6)
    assert ("j1", "idc02") not in f


def test_detect_slowdown():
    runs = _series(n=10, dur=10.0)
    # latest run 3x baseline
    last = _env(dur=35.0, ts="2026-12-02T00:00:00+00:00")
    runs.append(last)
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    types = [x["type"] for x in f.get(("j1", "idc02"), [])]
    assert "slowdown" in types


def test_detect_no_slowdown_below_ratio_or_delta():
    runs = _series(n=10, dur=100.0)
    runs.append(_env(dur=150.0, ts="2026-12-02T00:00:00+00:00"))  # 1.5x
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    assert ("j1", "idc02") not in f
    # tiny absolute delta doesn't count even at 3x
    runs = _series(n=10, dur=1.0)
    runs.append(_env(dur=3.5, ts="2026-12-02T00:00:00+00:00"))
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    assert ("j1", "idc02") not in f


def test_detect_needs_baseline():
    runs = _series(n=3, dur=10.0) + [_env(dur=99.0,
                                       ts="2026-12-02T00:00:00+00:00")]
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    assert ("j1", "idc02") not in f


def test_detect_ignores_failed_runs_for_duration():
    runs = _series(n=10, dur=10.0)
    runs.append(_env(dur=999.0, rc=1, result="exit-code",
                     ts="2026-12-02T00:00:00+00:00"))
    f = jrd.detect(runs, {}, 3, 2.0, 5.0, 6)
    # the 999s run is a failure — excluded from slowdown math; but it IS
    # a trailing failure so rc-streak needs 3, single fail -> nothing
    assert ("j1", "idc02") not in f


def test_card_id_slug():
    cid = jrd.card_id_for("ansible:playbooks/litellm-idc02-migration.yml",
                          "tony_dell")
    assert cid.startswith("jobrun-regress-")
    assert "tony-dell" in cid and ":" not in cid and "/" not in cid
