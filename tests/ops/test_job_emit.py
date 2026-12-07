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
    monkeypatch.setattr(je, "_mirror_mddb",
                        lambda env: (_ for _ in ()).throw(OSError("down")))
    env = je._envelope_manual("j", "h", {"rc": 0})
    out = je.emit(env)
    assert out["jsonl"].endswith("runs.jsonl")
    assert "mddb_error" in out  # degraded, not raised
    assert (tmp_path / "runs.jsonl").exists()


def test_manifest_pilot_jobs_emit_run():
    man = je._manifest_job("mddb-ops-growth-check", "idc02")
    assert man.get("emit_run") is True
    assert "db_size_gib" in (man.get("emit_metrics") or [])
