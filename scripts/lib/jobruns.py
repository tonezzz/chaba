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
are bounded by max_pages*page_size. Doc keys embed a sortable
timestamp (<job_id>/<YYYYMMDDTHHMMSS>p<P>) but search order is not
contractual. `since` is pushed server-side as the /v1/search `filter`
MetaFilter {ts:{gte:...}} (mddb >= 2.18; silently ignored on older
servers, where the client-side ts_end check still applies) —
job-emit stamps meta.ts=ts_end(UTC) on every doc, so a windowed fetch
touches only in-window docs instead of materializing the whole
collection per page (~60s/page on 327k docs before the filter,
card job-run-distill-mddb-scan-fix). Docs predating the ts meta are
invisible to filtered fetches — the window refills organically, no
backfill. The client-side ts_end parse still runs on returned docs.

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
MAX_PAGES = 40          # 40k docs ceiling per scan. since=-filtered
                        # fetches are server-side bounded by the window;
                        # this cap only limits since=None full scans
                        # (collection passed 327k docs 2026-12-13 —
                        # unfiltered callers should pass a window).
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


def _response_total(hdrs: dict):
    """X-Total-Count from a /v1/search response (mddb >= 2.18), or None
    on older servers / non-numeric values."""
    for k in ("X-Total-Count", "x-total-count"):
        v = hdrs.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                return None
    return None


def iter_docs(page: int = PAGE, max_pages: int = MAX_PAGES,
              timeout: int = 60, meta_filter: dict | None = None):
    """Yield raw MDDB docs from the job-runs collection (offset paging).
    `meta_filter` maps to the /v1/search `filter` field — the server-side
    MetaFilter predicate (mddb >= 2.18; an unknown field on older
    servers, where callers' client-side checks still apply). Filtered
    fetches also send sort=updatedAt desc: if the window ever exceeds
    the MAX_PAGES ceiling, truncation keeps the NEWEST in-window docs
    instead of an arbitrary key-order slice (unfiltered scans keep the
    cheap key order — they should pass a window anyway). Hitting the
    ceiling is loud: a stderr warning fires when X-Total-Count shows
    unfetched docs remain (or when the header is absent and the last
    page was full)."""
    offset = 0
    total = None
    for _ in range(max_pages):
        body = {"collection": COLLECTION, "query": "", "limit": page,
                "offset": offset}
        if meta_filter:
            body["filter"] = meta_filter
            body["sort"] = "updatedAt"
            body["asc"] = False
        hdrs: dict = {}
        docs = mddb_post(_base(), "search", body, timeout=timeout,
                         hdrs=hdrs)
        if total is None:
            total = _response_total(hdrs)
        if not docs:
            return
        yield from docs
        offset += len(docs)
        if len(docs) < page:
            return
    if total is not None and offset < total:
        print(f"warn: jobruns fetch truncated — {offset}/{total} docs "
              f"in window (max_pages={max_pages} x page={page}); "
              "tighten the window or raise JOBRUNS_MAX_PAGES",
              file=sys.stderr)
    elif total is None:
        # Reaching here means the last page was full — more docs may
        # exist and no X-Total-Count can prove otherwise.
        print(f"warn: jobruns fetch hit max_pages={max_pages} without "
              "X-Total-Count — result may be truncated",
              file=sys.stderr)


def fetch_runs(since=None, job_id: str | None = None,
               host: str | None = None, kind: str | None = None,
               max_pages: int = MAX_PAGES, timeout: int = 60) -> list[dict]:
    """All parseable envelopes matching the filters, sorted by ts_end
    ascending. `since` accepts a datetime or ISO string; docs without a
    parseable ts are kept only when since is None. When `since` is set
    it is also sent as filter={ts:{gte:<UTC ISO>}} so the server only
    materializes in-window docs (meta.ts is stamped by job-emit;
    pre-meta docs are excluded — see module docstring)."""
    if isinstance(since, str):
        since = _parse_ts(since)
    meta_filter = None
    if since is not None:
        sdt = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
        meta_filter = {"ts": {"gte": sdt.astimezone(timezone.utc)
                              .isoformat(timespec="seconds")}}
    # job_id/host are meta-stamped by job-emit on every doc since the
    # MetaFilter era — pushing them server-side turns a per-job check
    # from ~8 whole-window pages into ~1 (verified: 385k-window ->
    # 668 docs for one job@host). Client-side checks below stay as the
    # fallback for docs predating the meta stamps.
    if job_id or host:
        meta_filter = meta_filter or {}
        if job_id:
            meta_filter["job_id"] = [str(job_id)]
        if host:
            meta_filter["host"] = [str(host)]
    out = []
    for doc in iter_docs(max_pages=max_pages, timeout=timeout,
                         meta_filter=meta_filter):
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
