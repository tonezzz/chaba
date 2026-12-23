#!/usr/bin/env python3
"""job-emit.py — uniform run-metadata emit for ssot.jobs jobs.

Card job-run-metadata-unified-sink (phase A). render-jobs.py wires this
as ExecStopPost for jobs declaring `emit_run: true` or `emit_metrics:`.
Every job otherwise loses its run envelope (rc, duration, unit result)
to rotating journals — this captures it once, uniformly.

Envelope (one JSON object per run):

  {kind: "job-run", job_id, host, unit, ts_start, ts_end, duration_s,
   rc, service_result, exit_code, exit_status, invocation_id,
   metrics: {...}}

Sinks — both best-effort; this script exits 0 on sink failure and the
rendered unit prefixes ExecStopPost with '-' so emit can never fail a
job (report-plane degradation is warn-only, never a job verdict —
card job-run-wrapper-marks-successful-jobs-fa-98dc01):

  1. MDDB collection "job-runs" on :11027         — fleet-shared,
     agent-queryable surface (docs carry the envelope as contentMd,
     queryable dims in list-valued meta). Mirrored with retry/backoff
     (MDDB_RETRY_DELAYS_S) so a transient mddb blip doesn't drop the
     fleet record; total added delay stays well under the ExecStopPost
     budget.
  2. append %h/var/chaba/reports/job-runs.jsonl  — per-host durable
     series (same dir convention as config.results timeline.jsonl),
     written AFTER the mirror attempt so its record carries the final
     per-sink status.

Report-vs-job semantics (same card): the envelope gains an `emit`
object — {"jsonl": "ok"|"error: ..", "mddb": "ok"|"skipped"|
"error: .."|"self"} — separating the report plane from the job
verdict. rc/service_result remain the job's own truth; emit.mddb
records whether THIS run's mirror landed. The MDDB doc carries
emit={"jsonl": "ok", "mddb": "self"} (a landed doc proves its own
sink; emit.jsonl is optimistic — a jsonl failure after a successful
mirror is a double-fault recorded in the journal line only). The
local JSONL line carries the final mddb status, so an mddb outage
correlates durably instead of living only in the journal.

Metrics extraction (opt-in per job in ssot.jobs.yml):

  emit_metrics: [key, ...]        — top-level keys to lift
  emit_metrics_from: <path>       — JSON file to read; default tries
                                    reports/<job_id>/latest.json then
                                    reports/<job_id>/stats.jsonl last
                                    line. %h/~ expanded. Dotted keys
                                    ("a.b") walk one level of nesting.

Env (set by systemd for ExecStopPost): SERVICE_RESULT, EXIT_CODE,
EXIT_STATUS, INVOCATION_ID. Fallback: `systemctl --user show <unit>`
for Result/ExecMainStatus/timestamps when env is absent (manual runs).

Usage:
  job-emit.py --job <id> --host <ssot-host> [--unit <unit>] [--dry-run]
  job-emit.py --kind ansible-run --job ansible:<playbook> --host <h> \
      --rc N --dur-s F --set k=v ...        # library/CLI emit for
                                            # non-systemd producers
                                            # (ansible-ledger bridge)

Env: JOB_RUNS_JSONL (override sink path), MDDB_CMS_URL/MDDB_BASE
(default http://100.102.134.91:11027), JOB_EMIT_MIRROR=0 disables MDDB.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
# Metrics ride the envelope into BOTH sinks (jsonl + MDDB contentMd) —
# cap any single declared value so a fat stats doc can't bloat every
# run record. Oversize values degrade to a marker, never dropped keys.
MAX_METRIC_VALUE_BYTES = 16384
JSONL_ENV = "JOB_RUNS_JSONL"
DEFAULT_JSONL = "var/chaba/reports/job-runs.jsonl"
MDDB = (os.environ.get("MDDB_CMS_URL")
        or os.environ.get("MDDB_BASE")
        or "http://100.102.134.91:11027").rstrip("/")
COLLECTION = "job-runs"
# Seconds to wait before each MDDB mirror attempt (first is immediate).
# Bounded so ExecStopPost stays inside the default TimeoutStopSec even
# when mddb is down; JOB_EMIT_MIRROR_RETRY_DELAYS="0" restores
# single-shot.
MDDB_RETRY_DELAYS_S = tuple(
    float(x) for x in os.environ.get(
        "JOB_EMIT_MIRROR_RETRY_DELAYS", "0,5,15").split(",") if x)
MIRROR = os.environ.get("JOB_EMIT_MIRROR", "1") != "0"
# Per-doc TTL (seconds from ingest) — mddb TTLManager backstop so ledger
# docs self-reap even when the daily prune-old-docs sweep can't finish
# (same pattern as host-logs, card timer-alert-idc03-prune-old-docs /
# commit bfe57a3f). Must stay >= the declared job-runs retention
# (ssot.mddb-retention.yml, currently 21d) so the sweep stays the primary
# deleter and TTL only fires on sweep outages. 0 disables.
DOC_TTL = int(os.environ.get(
    "JOB_EMIT_DOC_TTL", str(21 * 86400 + 3600)))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone().isoformat(timespec="seconds")


def _expand(p: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(
        p.replace("%h", str(Path.home()))))).expanduser()


def _manifest_job(job_id: str, host: str) -> dict:
    try:
        import yaml
        man = yaml.safe_load(MANIFEST.read_text())
    except Exception:
        return {}
    for j in man.get("jobs", []):
        if j.get("id") == job_id and j.get("host") == host:
            return j
    # host-less fallback: unique id match (ad-hoc/manual emits)
    hits = [j for j in man.get("jobs", []) if j.get("id") == job_id]
    return hits[0] if len(hits) == 1 else {}


def _dig(obj, key: str):
    cur = obj
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def _metrics(job: dict, job_id: str) -> dict:
    names = job.get("emit_metrics") or []
    if not names:
        return {}
    src = job.get("emit_metrics_from")
    candidates = []
    if src:
        candidates.append(_expand(str(src)))
    else:
        base = REPO / "reports" / job_id
        candidates += [base / "latest.json"]
        candidates.append(base / "stats.jsonl")  # last line wins
    data = None
    for c in candidates:
        try:
            if c.suffix == ".jsonl":
                lines = [l for l in c.read_text().splitlines() if l.strip()]
                if lines:
                    data = json.loads(lines[-1])
                    break
            elif c.exists():
                data = json.loads(c.read_text())
                break
        except Exception:
            continue
    if not isinstance(data, dict):
        return {}
    out = {}
    for k in names:
        v, ok = _dig(data, str(k))
        if not ok:
            continue
        try:
            nbytes = len(json.dumps(v, default=str))
        except Exception:
            nbytes = 0
        if nbytes > MAX_METRIC_VALUE_BYTES:
            out[str(k)] = {"_omitted": "oversize", "bytes": nbytes}
            continue
        out[str(k)] = v
    return out


def _systemctl_show(unit: str) -> dict:
    try:
        r = subprocess.run(
            ["systemctl", "--user", "show", unit, "-p",
             "LoadState,Result,ExecMainStatus,ActiveEnterTimestamp,"
             "ExecMainStartTimestamp,ExecMainExitTimestamp,"
             "InactiveEnterTimestamp,InvocationID"],
            capture_output=True, text=True, timeout=10)
        out = {}
        for line in r.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
        # `show` on a not-found unit returns type defaults
        # (Result=success, ExecMainStatus=0) — never record those as
        # a real run.
        if out.get("LoadState") == "not-found":
            return {}
        return out
    except Exception:
        return {}


def _parse_ts(s: str):
    if not s or s in ("n/a", "0"):
        return None
    try:
        # systemd prints "Mon 2026-12-07 10:00:00 +07" — strip weekday;
        # %z rejects a bare ±HH offset, normalize to ±HH:MM first.
        body = s.split(" ", 1)[1]
        m = re.search(r"([+-]\d{2})$", body)
        if m:
            body = body[:m.start()] + m.group(1) + ":00"
        return datetime.strptime(body, "%Y-%m-%d %H:%M:%S %z")
    except Exception:
        return None


def _envelope_systemd(job_id: str, host: str, unit: str) -> dict:
    show = _systemctl_show(unit) if unit else {}
    env_result = os.environ.get("SERVICE_RESULT") or show.get("Result") or ""
    rc_raw = (os.environ.get("EXIT_STATUS")
              or show.get("ExecMainStatus") or "")
    try:
        rc = int(rc_raw) if rc_raw != "" else None
    except ValueError:
        rc = None
    # oneshot units never populate ActiveEnterTimestamp — the main
    # process start/exit pair is the real run window.
    t0 = (_parse_ts(show.get("ExecMainStartTimestamp", ""))
          or _parse_ts(show.get("ActiveEnterTimestamp", "")))
    t1 = (_parse_ts(show.get("ExecMainExitTimestamp", ""))
          or _parse_ts(show.get("InactiveEnterTimestamp", "")))
    now = _now()
    dur = (t1 - t0).total_seconds() if (t0 and t1) else None
    job = _manifest_job(job_id, host)
    return {
        "kind": "job-run", "job_id": job_id, "host": host, "unit": unit,
        "ts_start": _iso(t0) if t0 else None,
        "ts_end": _iso(t1) if t1 else _iso(now),
        "duration_s": round(dur, 3) if dur is not None else None,
        "rc": rc,
        "service_result": env_result or None,
        "exit_code": os.environ.get("EXIT_CODE") or None,
        "exit_status": os.environ.get("EXIT_STATUS") or None,
        "invocation_id": (os.environ.get("INVOCATION_ID")
                          or show.get("InvocationID") or None),
        "metrics": _metrics(job, job_id),
    }


def _envelope_manual(job_id: str, host: str, extra: dict) -> dict:
    now = _now()
    env = {
        "kind": extra.get("kind", "job-run"),
        "job_id": job_id, "host": host, "unit": None,
        "ts_start": extra.get("ts_start"),
        "ts_end": _iso(now),
        "duration_s": extra.get("dur_s"),
        "rc": extra.get("rc"),
        "service_result": extra.get("result"),
        "exit_code": None, "exit_status": None, "invocation_id": None,
        "metrics": {},
    }
    for k, v in (extra.get("metrics") or {}).items():
        env["metrics"][k] = v
    return env


def _jsonl_path() -> Path:
    if os.environ.get(JSONL_ENV):
        return _expand(os.environ[JSONL_ENV])
    return Path.home() / DEFAULT_JSONL


def _append_jsonl(env: dict) -> str:
    p = _jsonl_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as f:
        f.write(json.dumps(env, default=str) + "\n")
    return str(p)


def _utc_iso(s: str) -> str:
    """UTC ISO-8601 for the meta `ts` field. Meta values string-compare
    in mddb filters/sweeps, so the offset must be normalized — a +07:00
    ts_end would sort wrong against +00:00 cutoffs."""
    try:
        dt = datetime.fromisoformat(str(s))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        return _now().astimezone(timezone.utc).isoformat(timespec="seconds")


def _mirror_mddb(env: dict) -> str:
    if not MIRROR:
        return "skipped"
    ts = env.get("ts_end") or _iso(_now())
    compact = ts.replace(":", "").replace("+", "p").replace("-", "")
    key = f"{env['job_id']}/{compact}"
    meta = {
        "job_id": [str(env["job_id"])], "host": [str(env["host"])],
        "kind": [str(env.get("kind", "job-run"))],
        "unit": [str(env.get("unit") or "")],
        "rc": ["" if env.get("rc") is None else str(env["rc"])],
        "service_result": [str(env.get("service_result") or "")],
        "duration_s": ["" if env.get("duration_s") is None
                       else str(env["duration_s"])],
        # ts = ts_end in UTC — the server-side filter/sweep key
        # (jobruns.fetch_runs since=, ssot.mddb-retention job-runs).
        "ts": [_utc_iso(ts)],
        "written_by": ["scripts/ops/job-emit.py"],
        "lang": ["en"],
    }
    body = {
        "collection": COLLECTION, "key": key, "lang": "en",
        "contentMd": "```json\n" + json.dumps(env, indent=1, default=str)
                     + "\n```",
        "meta": meta,
        # Ledger docs are never vector-searched (every reader uses
        # query="" + meta filters) — skip embeddings at ingest. The cms
        # quadlet's MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs already
        # covers this server-side; the per-request flag keeps the
        # intent producer-side if that env is ever dropped
        # (card job-runs-growth-policy-retention-30d-21d-6a2e6e).
        "options": {"skipEmbeddings": True},
    }
    if DOC_TTL > 0:
        body["ttl"] = DOC_TTL
    req = urllib.request.Request(
        f"{MDDB}/v1/add", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return f"mddb {r.status}"


def _mirror_mddb_retry(env: dict) -> str:
    """_mirror_mddb with bounded backoff — a restarting/wedged mddb
    shouldn't silently drop the fleet-shared run record. Raises the
    last error when every attempt fails (emit() degrades it)."""
    last = None
    for i, delay in enumerate(MDDB_RETRY_DELAYS_S or (0,)):
        if delay:
            time.sleep(delay)
        try:
            return _mirror_mddb(env)
        except Exception as e:
            last = e
    raise last


def emit(env: dict) -> dict:
    """Mirror MDDB + append JSONL. Sink failures degrade, never raise.

    Order matters for the `emit` block: the MDDB mirror goes first so
    the local JSONL record (the per-host durable series, and the file
    job-health evidence cites) can carry the FINAL mddb status. The
    mirrored doc gets emit={"jsonl": "ok", "mddb": "self"} — see the
    module docstring for the optimistic-jsonl edge case."""
    out = {"jsonl": None, "mddb": None}
    env_m = dict(env)
    env_m["emit"] = {"jsonl": "ok", "mddb": "self"}
    try:
        out["mddb"] = _mirror_mddb_retry(env_m)
        mstat = "skipped" if out["mddb"] == "skipped" else "ok"
    except Exception as e:
        out["mddb_error"] = f"{type(e).__name__}: {e}"
        mstat = "error"
    env_j = dict(env)
    env_j["emit"] = {"jsonl": "ok", "mddb": mstat}
    try:
        out["jsonl"] = _append_jsonl(env_j)
    except Exception as e:
        out["jsonl_error"] = f"{type(e).__name__}: {e}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--job", required=True)
    ap.add_argument("--host", default=socket.gethostname())
    ap.add_argument("--unit", default=os.environ.get("UNIT", ""))
    ap.add_argument("--kind", default="job-run")
    ap.add_argument("--rc", type=int, default=None)
    ap.add_argument("--dur-s", type=float, default=None)
    ap.add_argument("--result", default=None)
    ap.add_argument("--set", action="append", default=[],
                    help="metrics k=v (repeatable)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.kind == "job-run" and (a.unit or os.environ.get("SERVICE_RESULT")):
        env = _envelope_systemd(a.job, a.host, a.unit)
    else:
        metrics = {}
        for kv in a.set:
            k, _, v = kv.partition("=")
            try:
                metrics[k] = json.loads(v)
            except Exception:
                metrics[k] = v
        env = _envelope_manual(a.job, a.host, {
            "kind": a.kind, "rc": a.rc, "dur_s": a.dur_s,
            "result": a.result, "metrics": metrics})

    if a.dry_run:
        print(json.dumps(env, indent=1, default=str))
        return 0
    sinks = emit(env)
    # "ok" = emit succeeded; surface the real run result so the journal
    # line can't read green on a failed unit (OPS-2231).
    print(json.dumps({"ok": True, "job": a.job,
                      "service_result": env.get("service_result"),
                      "rc": env.get("rc"), **sinks}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
