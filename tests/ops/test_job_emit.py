"""job-emit coverage (job-run-metadata-unified-sink phase A).

Pins the envelope contract and the safe-degradation rules: sink
failures must never raise (emit is ExecStopPost on live jobs), a
not-found unit must not inherit systemctl's type defaults as a real
run, and emit_metrics must only lift declared keys from a readable
JSON source.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "job_emit", REPO / "scripts/ops/job-emit.py")
je = importlib.util.module_from_spec(SPEC)
sys.modules["job_emit"] = je
SPEC.loader.exec_module(je)


def test_envelope_manual_shape():
    env = je._envelope_manual("job-x", "idc02", {
        "kind": "job-run", "rc": 0, "dur_s": 1.5,
        "result": "success", "metrics": {"a": 1}})
    for k in ("kind", "job_id", "host", "ts_end", "duration_s", "rc",
              "service_result", "metrics"):
        assert k in env
    assert env["job_id"] == "job-x" and env["metrics"] == {"a": 1}


def test_metrics_dotted_keys(tmp_path, monkeypatch):
    src = tmp_path / "latest.json"
    src.write_text(json.dumps({"outer": {"inner": 42}, "flat": "x"}))
    job = {"emit_metrics": ["outer.inner", "flat", "missing"],
           "emit_metrics_from": str(src)}
    assert je._metrics(job, "j") == {"outer.inner": 42, "flat": "x"}


def test_metrics_missing_source_returns_empty():
    job = {"emit_metrics": ["a"],
           "emit_metrics_from": "/nonexistent/nope.json"}
    assert je._metrics(job, "j") == {}


def test_metrics_oversize_value_marked(tmp_path):
    src = tmp_path / "latest.json"
    src.write_text(json.dumps({"fat": {"blob": "x" * 40000}, "ok": 1}))
    job = {"emit_metrics": ["fat", "ok"],
           "emit_metrics_from": str(src)}
    out = je._metrics(job, "j")
    assert out["ok"] == 1
    assert out["fat"]["_omitted"] == "oversize"
    assert out["fat"]["bytes"] > je.MAX_METRIC_VALUE_BYTES


def test_systemctl_not_found_returns_empty(monkeypatch):
    class R:
        stdout = ("LoadState=not-found\nResult=success\n"
                  "ExecMainStatus=0\n")
    monkeypatch.setattr(je.subprocess, "run", lambda *a, **k: R())
    assert je._systemctl_show("ghost.service") == {}


def test_emit_sinks_never_raise(monkeypatch, tmp_path):
    monkeypatch.setenv("JOB_RUNS_JSONL", str(tmp_path / "runs.jsonl"))
    monkeypatch.setattr(je, "MDDB_RETRY_DELAYS_S", (0,))
    monkeypatch.setattr(je, "_mirror_mddb",
                        lambda env: (_ for _ in ()).throw(OSError("down")))
    env = je._envelope_manual("j", "h", {"rc": 0})
    out = je.emit(env)
    assert out["jsonl"].endswith("runs.jsonl")
    assert "mddb_error" in out  # degraded, not raised
    assert (tmp_path / "runs.jsonl").exists()
    # the durable record carries the report-plane verdict next to the
    # job verdict — emit.mddb=error is what correlates rc!=0 runs with
    # an mddb outage (job-run-wrapper-marks-successful-jobs card)
    line = json.loads((tmp_path / "runs.jsonl").read_text().splitlines()[-1])
    assert line["emit"] == {"jsonl": "ok", "mddb": "error"}


def test_emit_mddb_ok_and_retry(monkeypatch, tmp_path):
    monkeypatch.setenv("JOB_RUNS_JSONL", str(tmp_path / "runs.jsonl"))
    calls = []

    def flaky(env):
        calls.append(1)
        if len(calls) < 3:
            raise OSError("conn refused")
        return "mddb 200"

    monkeypatch.setattr(je, "MDDB_RETRY_DELAYS_S", (0, 0, 0))
    monkeypatch.setattr(je.time, "sleep", lambda s: None)
    monkeypatch.setattr(je, "_mirror_mddb", flaky)
    env = je._envelope_manual("j", "h", {"rc": 0})
    out = je.emit(env)
    assert out["mddb"] == "mddb 200" and len(calls) == 3
    line = json.loads((tmp_path / "runs.jsonl").read_text().splitlines()[-1])
    assert line["emit"] == {"jsonl": "ok", "mddb": "ok"}


def test_mirror_mddb_doc_carries_emit_self(monkeypatch, tmp_path):
    """The MDDB doc's envelope marks emit.mddb='self' — a landed doc
    proves its own sink; emit.jsonl is the optimistic-at-mirror-time
    status (documented edge)."""
    captured = {}

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        captured["body"] = json.loads(req.data)
        return R()

    monkeypatch.setattr(je.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(je, "MDDB_RETRY_DELAYS_S", (0,))
    monkeypatch.setenv("JOB_RUNS_JSONL", str(tmp_path / "runs.jsonl"))
    env = je._envelope_manual("j", "h", {"rc": 0})
    je.emit(env)
    doc_env = json.loads(
        captured["body"]["contentMd"].split("```json\n", 1)[1]
        .rsplit("```", 1)[0])
    assert doc_env["emit"] == {"jsonl": "ok", "mddb": "self"}


def test_manifest_pilot_jobs_emit_run():
    man = je._manifest_job("mddb-ops-growth-check", "idc02")
    assert man.get("emit_run") is True
    assert "db_size_gib" in (man.get("emit_metrics") or [])


def test_utc_iso_normalizes_offset():
    assert (je._utc_iso("2026-12-13T17:00:00+07:00")
            == "2026-12-13T10:00:00+00:00")
    assert (je._utc_iso("2026-12-13T10:00:00+00:00")
            == "2026-12-13T10:00:00+00:00")
    # naive timestamps are treated as UTC, never local
    assert (je._utc_iso("2026-12-13T10:00:00")
            == "2026-12-13T10:00:00+00:00")
    # unparseable input degrades to now-UTC, still filter-comparable
    assert je._utc_iso("garbage").endswith("+00:00")


def test_mirror_mddb_meta_carries_ts_utc(monkeypatch):
    """meta.ts = ts_end normalized to UTC — the key the jobruns fetch
    filter and the mddb-retention sweep compare as strings."""
    captured = {}

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        captured["body"] = json.loads(req.data)
        return R()

    monkeypatch.setattr(je.urllib.request, "urlopen", fake_urlopen)
    env = je._envelope_manual("j", "h", {"rc": 0})
    env["ts_end"] = "2026-12-13T17:00:00+07:00"
    assert je._mirror_mddb(env) == "mddb 200"
    assert captured["body"]["meta"]["ts"] == ["2026-12-13T10:00:00+00:00"]
    # TTL backstop rides every ledger doc (21d+1h default, env-tunable)
    assert captured["body"]["ttl"] == je.DOC_TTL == 21 * 86400 + 3600
