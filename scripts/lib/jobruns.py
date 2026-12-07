#!/usr/bin/env python3
"""jobruns.py — shared reader for the job-run metadata plane
(card job-run-metadata-rollout-distill, phase B/C of
job-run-metadata-unified-sink).

Primary source: MDDB collection "job-runs" on the CMS bank (:11027),
written by scripts/ops/job-emit.py (ExecStopPost on every
emit_run-declared ssot.jobs.yml job + the ansible-ledger bridge).
Each doc's contentMd carries one run envelope:

  {kind: "job-run"|"ansible-run", job_id, host, unit, ts_start,
   ts_end, duration_s, rc, service_result, exit_code, exit_status,
   invocation_id, metrics: {...}}

Sinks are best-effort dual-write (per-host
~/var/chaba/reports/job-runs.jsonl + this collection); this module
reads the fleet-shared MDDB side only — per-host jsonl is the
producer's local spool, not a query surface.

/v1/search has offset paging but no keyset/cursor (see
docs/ssot/jobs/mddb/2026-11-26-sweep-pagination-keyset.yml) — scans
are bounded by max_pages*page_size and filtered client-side. Doc keys
embed a sortable timestamp (<job_id>/<YYYYMMDDTHHMMSS>p<P>) but search
order is not contractual, so `since` filtering parses ts_end.

Legacy note (timeline.jsonl wrinkle): config.results /
~/var/chaba/reports/timeline.jsonl is a DIFFERENT contract —
dispatcher result_record rows {name,command,ok,exit_code,duration_ms}
plus ops-timeline events {ts,node,layer,status,summary,ref} share the
file. job-runs does NOT subsume it: different producers, different
schema, different consumers (report-system registry vs run metrics).
Collectors read both namespaces; kind= discriminates envelopes.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# this file lives at scripts/lib/jobruns.py — `lib.mddb_http` resolves
# only with scripts/ (the package parent) on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.mddb_http import post as mddb_post  # noqa: E402

COLLECTION = "job-runs"
# CMS bank — same default as fleet-jobs-report.py / job-emit.py.
MDDB = (os.environ.get("MDDB_BASE_URL")
        or os.environ.get("MDDB_CMS_URL")
        or os.environ.get("MDDB_BASE")
        or "http://100.102.134.91:11027/v1").rstrip("/")
if not MDDB.endswith("/v1"):
    MDDB += "/v1"

PAGE = 1000
MAX_PAGES = 40          # 40k docs ceiling per scan — job-runs is days
                        # old; raise deliberately if it outgrows this.
_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def _base() -> str:
    return MDDB


def _parse_ts(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def parse_envelope(doc: dict) -> dict | None:
    """MDDB doc -> run envelope dict, or None when contentMd isn't a
    job-run payload. Tolerates the ```json fence job-emit writes."""
    content = doc.get("contentMd") or ""
    m = _FENCE.search(content)
    raw = m.group(1) if m else content.strip()
    try:
        env = json.loads(raw)
    except Exception:
        # last resort: meta dims carry the queryable scalars
        meta = doc.get("meta") or {}
        env = {"kind": "job-run", "job_id": (meta.get("job_id") or [None])[0],
               "host": (meta.get("host") or [None])[0],
               "rc": _meta_int(meta.get("rc")),
               "service_result": _meta_str(meta.get("service_result")),
               "duration_s": _meta_float(meta.get("duration_s"))}
        env["_meta_only"] = True
    if not isinstance(env, dict) or not env.get("job_id"):
        return None
    env.setdefault("kind", "job-run")
    env["_ts"] = _parse_ts(env.get("ts_end") or env.get("ts_start"))
    return env


def _meta_int(v):
    try:
        return int((v or [""])[0]) if (v or [""])[0] != "" else None
    except Exception:
        return None


def _meta_str(v):
    return (v or [""])[0] or None


def _meta_float(v):
    try:
        return float((v or [""])[0]) if (v or [""])[0] != "" else None
    except Exception:
        return None


def iter_docs(page: int = PAGE, max_pages: int = MAX_PAGES,
              timeout: int = 60):
    """Yield raw MDDB docs from the job-runs collection (offset paging)."""
    offset = 0
    for _ in range(max_pages):
        docs = mddb_post(_base(), "search", {
            "collection": COLLECTION, "query": "", "limit": page,
            "offset": offset}, timeout=timeout)
        if not docs:
            return
        yield from docs
        offset += len(docs)
        if len(docs) < page:
            return


def fetch_runs(since=None, job_id: str | None = None,
               host: str | None = None, kind: str | None = None,
               max_pages: int = MAX_PAGES, timeout: int = 60) -> list[dict]:
    """All parseable envelopes matching the filters, sorted by ts_end
    ascending. `since` accepts a datetime or ISO string; docs without a
    parseable ts are kept only when since is None."""
    if isinstance(since, str):
        since = _parse_ts(since)
    out = []
    for doc in iter_docs(max_pages=max_pages, timeout=timeout):
        env = parse_envelope(doc)
        if env is None:
            continue
        if job_id and env.get("job_id") != job_id:
            continue
        if host and env.get("host") != host:
            continue
        if kind and env.get("kind") != kind:
            continue
        ts = env.get("_ts")
        if since is not None and (ts is None or ts < since):
            env.pop("_ts", None)
            continue
        env["_sort_ts"] = ts
        env.pop("_ts", None)
        out.append(env)
    # ts_end carries the EMITTING host's local offset — string sort is
    # only chronological within one offset, so order by the parsed
    # instant (naive/offset-less timestamps sort last, deterministically).
    out.sort(key=lambda e: (
        e.get("_sort_ts") or datetime.max.replace(tzinfo=timezone.utc),
        str(e.get("ts_end") or "")))
    for e in out:
        e.pop("_sort_ts", None)
    return out


def is_failure(env: dict) -> bool:
    """Run-level failure verdict. rc!=0 always counts; for systemd
    job-run envelopes a non-success service_result also counts
    (timeout/signal/exit-code with a clean main rc). ansible-run
    service_result is a mode tag ('check'/'run'), not a verdict —
    only its rc speaks."""
    rc = env.get("rc")
    if rc is not None and rc != 0:
        return True
    if env.get("kind") == "job-run":
        sr = env.get("service_result")
        if sr and sr != "success":
            return True
    return False


def latest_per_unit(runs: list[dict]) -> dict:
    """{(job_id, host, unit): newest envelope} — runs are ts_end-sorted
    by fetch_runs, so last write wins."""
    latest = {}
    for e in runs:
        latest[(e.get("job_id"), e.get("host"), e.get("unit"))] = e
    return latest
