#!/usr/bin/env python3
"""nlm-queue-watch.py — bounded read-only watcher for the NotebookLM deep tier.

RCA fix #5 (docs/ssot/jobs/ada/2026-11-30-kk-memory-retrieval-rca.yml on the
RCA dispatch branch): deep-tier rot went unnoticed ~4 weeks — 1,343 source
adds dead-lettered into write_queue.dead.json on the notebooklm-rest host
(idc02) while chat/ask started 502ing with RPCResponseTooLargeError. This
script is the reader; it never writes to any host.

Checks (all read-only):
  1. rest_health    — GET /health + /health/auth on notebooklm-rest
                      (unauthenticated): auth status + live queue depth.
  2. dead_queue     — ssh <rest-host> podman exec python stats over
                      /data/write_queue.dead.json: count, bytes, dead_reason
                      mix, newest dead_at. Delta vs --state file.
  3. live_queue     — oldest pending age in write_queue.json vs the
                      900s keepalive flush cadence.
  4. rpc_502_rate   — podman logs --since <window> notebooklm-rest:
                      RPCResponseTooLargeError / 502 / chat/ask counts.
  5. consumer_symptoms — journalctl ada-ha-{tony,michael} on mn01:
                      'notebooklm failed' lines in the window (the lanes
                      that call the REST API from the consumer side).

Bounded: every remote call has a hard timeout, log scans are --since
windowed and only counts cross the wire (remote grep -c), the dead-file
stats are computed inside the container so the ~12MB payload never
transfers, and --window-hours is capped. Exit 0 ok / 1 warn / 2 crit.

Usage:
  nlm-queue-watch.py                 # human-readable report
  nlm-queue-watch.py --json          # machine-readable
  nlm-queue-watch.py --window-hours 72 --no-state

Env: NLM_REST_HOST (default idc02), NLM_REST_PORT (3011),
     NLM_MCP_HOST (default mn01), NLM_REST_CONTAINER (notebooklm-rest),
     NLM_STATE (default ~/.cache/nlm-queue-watch.json).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REST_HOST = os.environ.get("NLM_REST_HOST", "idc02")
REST_PORT = int(os.environ.get("NLM_REST_PORT", "3011"))
MCP_HOST = os.environ.get("NLM_MCP_HOST", "mn01")
REST_CONTAINER = os.environ.get("NLM_REST_CONTAINER", "notebooklm-rest")
REST_BASE = f"http://{REST_HOST}:{REST_PORT}"
STATE = Path(os.environ.get(
    "NLM_STATE", Path.home() / ".cache/nlm-queue-watch.json"))

SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
CMD_TIMEOUT = 60          # per remote command, seconds
HTTP_TIMEOUT = 15
MAX_WINDOW_H = 168        # podman logs retention on the container is ~6d

# Dead-letter store is capped at _DEAD_MAX=2000 inside app.py; entries are
# permanent rejections, so the file only grows. Baseline 2026-11-30:
# 1343 entries / 12.1MB, all notebook 663ef269 (RCA evidence).
DEAD_COUNT_CRIT = 1900    # 95% of the 2000-entry trim cap — oldest history
                         # starts being dropped; the file can no longer
                         # represent the full loss backlog.
DEAD_DELTA_WARN = 0       # ANY new dead letter since last check is a warn:
                          # each one is a permanently lost source write.

# Live queue drains on the 900s keepalive flush; a transient upstream
# failure stops the flush early by design, so a little lag is normal.
QUEUE_STALE_WARN_S = 3600   # ~4 missed keepalive cycles
QUEUE_STALE_CRIT_S = 21600  # 6h — flush has been stuck for a working day
QUEUE_DEPTH_WARN = 100      # unbounded queue; steady state is ~0-2

# RPCResponseTooLargeError 502s: observed 3 in ~48h on notebook 663ef269,
# 3/4 chat/ask = 75% failure while other notebooks returned 200. chat/ask
# volume is ~2/day, so the count threshold dominates the rate threshold.
RPC_TOO_LARGE_WARN = 1
RPC_TOO_LARGE_CRIT = 3
ASK_MIN_SAMPLE = 4           # below this the 502 rate is noise
ASK_502_RATE_WARN = 0.5
ASK_502_RATE_CRIT = 0.8

# Consumer side: ada-ha lanes log 'notebooklm failed: ...' when the REST
# call dies. 0 in the 24h before this checker was written; the Nov-23/24
# migration window produced ~7 in 14d — a handful per day is the noise
# floor, a sustained stream means the deep tier is down for users.
CONSUMER_FAIL_WARN = 3


def log(msg: str) -> None:
    print(msg, flush=True)


def ssh(host: str, remote: str, timeout: int = CMD_TIMEOUT
        ) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            SSH + [host, remote], capture_output=True, text=True,
            timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"


def http_json(url: str, timeout: int = HTTP_TIMEOUT):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ------------------------------------------------------------ individual checks

def check_rest_health() -> dict:
    """Liveness + auth + live-queue depth via the unauthenticated probes."""
    out = {"name": "rest_health", "status": "ok", "detail": "", "metrics": {}}
    try:
        health = http_json(f"{REST_BASE}/health")
    except Exception as e:
        out.update(status="crit", detail=f"/health unreachable: {e}")
        return out
    try:
        auth = http_json(f"{REST_BASE}/health/auth")
    except Exception as e:
        out.update(status="warn",
                   detail=f"/health ok but /health/auth failed: {e}")
        return out
    queued = auth.get("queued_writes")
    out["metrics"] = {"auth": auth.get("auth"), "queued_writes": queued,
                      "keepalive_interval_s": auth.get("keepalive_interval_s")}
    if auth.get("auth") != "ok":
        out.update(status="crit",
                   detail=f"auth={auth.get('auth')!r} — deep tier cannot "
                          "write or read until re-auth")
    elif isinstance(queued, int) and queued >= QUEUE_DEPTH_WARN:
        out.update(status="warn",
                   detail=f"live write queue depth {queued} >= "
                          f"{QUEUE_DEPTH_WARN}")
    else:
        out["detail"] = f"auth={auth.get('auth')} queued={queued}"
    return out


def dead_stats_remote() -> dict:
    """Run the stats snippet inside the container; returns parsed dict."""
    snippet = (
        "import json,os,collections\n"
        f"p='/data/write_queue.dead.json'\n"
        "try:\n"
        "    d=json.load(open(p))\n"
        "except FileNotFoundError:\n"
        "    print(json.dumps({'missing': True}))\n"
        "    raise SystemExit(0)\n"
        "print(json.dumps({\n"
        " 'count': len(d), 'bytes': os.path.getsize(p),\n"
        " 'reasons': dict(collections.Counter(\n"
        "   e.get('dead_reason') or '?' for e in d)),\n"
        " 'newest_dead_at': max((e.get('dead_at') or '' for e in d),\n"
        "                      default=''),\n"
        " 'newest_ts': max((e.get('ts') or 0 for e in d), default=0),\n"
        " 'oldest_ts': min((e.get('ts') or 0 for e in d), default=0),\n"
        " 'notebooks': dict(collections.Counter(\n"
        "   e.get('notebook_id') for e in d)),\n"
        " 'kinds': dict(collections.Counter(\n"
        "   e.get('kind') for e in d)),\n"
        "}))")
    # base64 so the multi-line snippet survives shell quoting intact.
    b64 = base64.b64encode(snippet.encode()).decode()
    remote = (f"podman exec {REST_CONTAINER} python3 -c "
              f"\"import base64;exec(base64.b64decode('{b64}'))\"")
    rc, out, err = ssh(REST_HOST, remote)
    if rc != 0:
        raise RuntimeError(f"ssh/podman rc={rc}: {(err or out).strip()[:200]}")
    return json.loads(out.strip().splitlines()[-1])


def check_dead_queue(state: dict) -> dict:
    out = {"name": "dead_queue", "status": "ok", "detail": "", "metrics": {}}
    try:
        st = dead_stats_remote()
    except Exception as e:
        out.update(status="warn", detail=f"dead-queue probe failed: {e}")
        return out
    if st.get("missing"):
        out["detail"] = "write_queue.dead.json absent (pre-dead-letter deploy?)"
        return out
    count = int(st.get("count") or 0)
    prev = (state.get("dead_queue") or {}).get("count")
    delta = count - prev if isinstance(prev, int) else None
    out["metrics"] = {
        "count": count, "bytes": st.get("bytes"),
        "reasons": st.get("reasons"), "kinds": st.get("kinds"),
        "notebooks": st.get("notebooks"),
        "newest_dead_at": st.get("newest_dead_at"),
        "prev_count": prev, "delta": delta,
    }
    problems = []
    if count >= DEAD_COUNT_CRIT:
        problems.append(f"count {count} >= {DEAD_COUNT_CRIT} "
                        "(approaching _DEAD_MAX trim)")
    if delta is not None and delta > DEAD_DELTA_WARN:
        problems.append(f"grew +{delta} since last check "
                        f"({prev} -> {count})")
    if problems:
        out.update(status="crit" if count >= DEAD_COUNT_CRIT else "warn",
                   detail="; ".join(problems))
    else:
        out["detail"] = (f"{count} dead letters "
                         f"({st.get('bytes', 0)}B), newest "
                         f"{st.get('newest_dead_at') or '?'}"
                         + (f", delta {delta:+d}" if delta is not None else ""))
    return out


def check_live_queue() -> dict:
    """Oldest pending write age — the queue should drain every ~15min."""
    out = {"name": "live_queue", "status": "ok", "detail": "", "metrics": {}}
    remote = ("python3 -c \"import json,os,time;"
              "q=json.load(open('/home/tony/.local/share/notebooklm/"
              "notebooklm-rest-data/write_queue.json'));"
              "print(json.dumps({'n':len(q),"
              "'oldest_age_s':(time.time()-min(e.get('ts') or time.time()"
              " for e in q)) if q else 0}))\"")
    rc, out_s, err = ssh(REST_HOST, remote)
    if rc != 0:
        # Host-side path may differ; fall back to the container mount.
        remote = (f"podman exec {REST_CONTAINER} python3 -c "
                  "\"import json,time;"
                  "q=json.load(open('/data/write_queue.json'));"
                  "print(json.dumps({'n':len(q),"
                  "'oldest_age_s':(time.time()-min(e.get('ts') or time.time()"
                  " for e in q)) if q else 0}))\"")
        rc, out_s, err = ssh(REST_HOST, remote)
    if rc != 0:
        out.update(status="warn",
                   detail=f"live-queue probe failed: {(err or out_s)[:160]}")
        return out
    try:
        st = json.loads(out_s.strip().splitlines()[-1])
    except Exception as e:
        out.update(status="warn", detail=f"live-queue parse failed: {e}")
        return out
    n = int(st.get("n") or 0)
    age = float(st.get("oldest_age_s") or 0)
    out["metrics"] = {"depth": n, "oldest_age_s": round(age, 1)}
    if n == 0:
        out["detail"] = "queue empty"
    elif age >= QUEUE_STALE_CRIT_S or n >= QUEUE_DEPTH_WARN * 10:
        out.update(status="crit",
                   detail=f"{n} pending, oldest {age/3600:.1f}h — flush "
                          "stuck beyond a working day")
    elif age >= QUEUE_STALE_WARN_S or n >= QUEUE_DEPTH_WARN:
        out.update(status="warn",
                   detail=f"{n} pending, oldest {age/3600:.2f}h — flush "
                          "missing keepalive cycles")
    else:
        out["detail"] = f"{n} pending, oldest {age:.0f}s (normal lag)"
    return out


def check_rpc_502(window_h: int) -> dict:
    """RPCResponseTooLargeError + 502 rate on chat/ask in the window."""
    out = {"name": "rpc_502_rate", "status": "ok", "detail": "",
           "metrics": {"window_hours": window_h}}
    # grep -c exits 1 on zero matches — `|| true` keeps rc meaningful.
    remote = (
        f"podman logs --since {window_h}h {REST_CONTAINER} 2>&1 | "
        "grep -c RPCResponseTooLargeError || true; "
        f"podman logs --since {window_h}h {REST_CONTAINER} 2>&1 | "
        "grep -c '502 Bad Gateway' || true; "
        f"podman logs --since {window_h}h {REST_CONTAINER} 2>&1 | "
        "grep -c 'chat/ask' || true")
    rc, res, err = ssh(REST_HOST, remote, timeout=120)
    if rc != 0:
        out.update(status="warn",
                   detail=f"log scan failed: {(err or res).strip()[:160]}")
        return out
    lines = [l.strip() for l in res.splitlines() if l.strip().isdigit()]
    if len(lines) < 3:
        out.update(status="warn",
                   detail=f"unexpected log-scan output: {res[:160]!r}")
        return out
    rpc_n, bad_n, ask_n = (int(lines[0]), int(lines[-2]), int(lines[-1]))
    out["metrics"].update(rpc_too_large=rpc_n, http_502=bad_n,
                          chat_ask=ask_n)
    rate = (bad_n / ask_n) if ask_n else 0.0
    out["metrics"]["ask_502_rate"] = round(rate, 3)
    problems = []
    if rpc_n >= RPC_TOO_LARGE_CRIT:
        problems.append(f"RPCResponseTooLargeError x{rpc_n} "
                        f">= {RPC_TOO_LARGE_CRIT}")
    elif rpc_n >= RPC_TOO_LARGE_WARN:
        problems.append(f"RPCResponseTooLargeError x{rpc_n}")
    if ask_n >= ASK_MIN_SAMPLE:
        if rate >= ASK_502_RATE_CRIT:
            problems.append(f"chat/ask 502 rate {rate:.0%} "
                            f">= {ASK_502_RATE_CRIT:.0%}")
        elif rate >= ASK_502_RATE_WARN:
            problems.append(f"chat/ask 502 rate {rate:.0%}")
    if problems:
        lvl = "crit" if (rpc_n >= RPC_TOO_LARGE_CRIT
                         or (ask_n >= ASK_MIN_SAMPLE
                             and rate >= ASK_502_RATE_CRIT)) else "warn"
        out.update(status=lvl, detail="; ".join(problems))
    else:
        out["detail"] = (f"{rpc_n} RPCResponseTooLargeError, "
                         f"{bad_n}/{ask_n} chat/ask 502 "
                         f"({rate:.0%}) in {window_h}h")
    return out


def check_consumer(window_h: int) -> dict:
    """Consumer-side symptom: ada-ha lanes on mn01 log 'notebooklm failed'."""
    out = {"name": "consumer_symptoms", "status": "ok", "detail": "",
           "metrics": {"window_hours": window_h, "host": MCP_HOST}}
    remote = (
        "journalctl --user -u ada-ha-tony.service -u ada-ha-michael.service "
        f"--since '{window_h} hours ago' --no-pager -o cat 2>/dev/null | "
        "grep -c 'notebooklm failed' || true")
    rc, res, err = ssh(MCP_HOST, remote, timeout=120)
    if rc != 0:
        out.update(status="warn",
                   detail=f"journal scan failed: {(err or res)[:160]}")
        return out
    try:
        n = int(res.strip().splitlines()[-1])
    except Exception:
        out.update(status="warn",
                   detail=f"unexpected journal output: {res[:160]!r}")
        return out
    out["metrics"]["notebooklm_failed_lines"] = n
    if n >= CONSUMER_FAIL_WARN:
        out.update(status="warn",
                   detail=f"{n} 'notebooklm failed' lines on {MCP_HOST} "
                          f"ada-ha lanes in {window_h}h")
    else:
        out["detail"] = f"{n} consumer failure lines in {window_h}h"
    return out


# ------------------------------------------------------------------ driver

def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    tmp.replace(STATE)


def run_checks(args) -> list[dict]:
    state = {} if args.no_state else load_state()
    checks = [
        check_rest_health(),
        check_dead_queue(state),
        check_live_queue(),
        check_rpc_502(args.window_hours),
        check_consumer(args.window_hours),
    ]
    if not args.no_state:
        for c in checks:
            if c["name"] == "dead_queue" and c.get("metrics", {}).get("count") is not None:
                state["dead_queue"] = {
                    "count": c["metrics"]["count"],
                    "at": datetime.now(timezone.utc).isoformat(
                        timespec="seconds")}
        state["last_run"] = datetime.now(timezone.utc).isoformat(
            timespec="seconds")
        save_state(state)
    return checks


def overall(checks: list[dict]) -> tuple[str, int]:
    rank = {"ok": 0, "warn": 1, "crit": 2}
    worst = max((rank.get(c["status"], 1) for c in checks), default=0)
    return {0: "ok", 1: "warn", 2: "crit"}[worst], worst


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--window-hours", type=int, default=24,
                    help=f"log/journal scan window (default 24, "
                         f"max {MAX_WINDOW_H})")
    ap.add_argument("--no-state", action="store_true",
                    help="do not read/write the delta state file")
    args = ap.parse_args()
    args.window_hours = max(1, min(args.window_hours, MAX_WINDOW_H))

    checks = run_checks(args)
    status, code = overall(checks)
    report = {"status": status, "at": datetime.now(timezone.utc)
              .isoformat(timespec="seconds"), "checks": checks}
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        log(f"nlm-queue-watch {status} at {report['at']} "
            f"(window {args.window_hours}h)")
        for c in checks:
            log(f"  [{c['status']:>4}] {c['name']}: {c['detail']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
