#!/usr/bin/env python3
"""NestTools tool-call telemetry — canonical event emitter + census.

Standard: docs/kb/nesttools-tool-call-telemetry-standard.md
  per-call event {v,event,event_id,lane,host,session,tool,ts,
                  latency_ms,ok,error_type} appended as JSONL to a
  per-host sink (default ~/var/chaba/reports/tool-calls.jsonl,
  override with CHABA_TOOL_CALLS_LOG).

Subcommands:
  emit-devin   export devin-lane tool calls from sessions.db
               tool_call_state into the sink (idempotent on event_id)
  census       aggregate the sink into per-lane/tool stats —
               the OPS-1925 dead-tools input
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCHEMA_V = 1
DEFAULT_SINK = Path(os.environ.get(
    "CHABA_TOOL_CALLS_LOG",
    "~/var/chaba/reports/tool-calls.jsonl")).expanduser()
DEVIN_DB = Path(os.environ.get(
    "DEVIN_SESSIONS_DB",
    "~/.local/share/devin/cli/sessions.db")).expanduser()
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]

HOST = socket.gethostname().split(".")[0]


# ------------------------------------------------------------------ events

def iso(ts_epoch: float | None) -> str:
    if not ts_epoch:
        return datetime.now().astimezone().isoformat(timespec="seconds")
    return datetime.fromtimestamp(ts_epoch).astimezone().isoformat(
        timespec="seconds")


def _tool_name(call: dict, upd: dict) -> str:
    for src in (upd, call):
        meta = (src or {}).get("_meta") or {}
        name = meta.get("cognition.ai/inferenceToolName")
        if name:
            return str(name)
    return str((call or {}).get("kind") or (upd or {}).get("kind") or "?")


def _verdict(upd: dict | None) -> tuple[bool, str | None]:
    """(ok, error_type) from the ACP ToolCallUpdate."""
    if not upd:
        return False, "interrupted"
    status = str(upd.get("status") or "")
    if status in ("failed", "error", "cancelled", "canceled"):
        return False, "failed_status"
    if status != "completed":
        return False, "unknown"
    meta = upd.get("_meta") or {}
    term = meta.get("terminal_exit") or {}
    code = term.get("exit_code")
    if isinstance(code, int) and code != 0:
        return False, "nonzero_exit"
    return True, None


def load_sink_ids(sink: Path) -> set[str]:
    ids = set()
    try:
        with sink.open(errors="replace") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                eid = ev.get("event_id")
                if eid:
                    ids.add(eid)
    except OSError:
        pass
    return ids


def append_events(events: list[dict], sink: Path) -> int:
    if not events:
        return 0
    sink.parent.mkdir(parents=True, exist_ok=True)
    with sink.open("a") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return len(events)


# ------------------------------------------------------------------ emitters

def emit_devin(db_path: Path = DEVIN_DB, sink: Path = DEFAULT_SINK,
               full: bool = False) -> dict:
    """Export tool_call_state rows as canonical devin-lane events.

    ts is the session's last_activity_at (sessions.db stores no per-call
    clock) — a documented floor; latency_ms is always null for this lane.
    """
    if not db_path.exists():
        return {"error": f"no sessions.db at {db_path}", "emitted": 0}
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    have = set() if full else load_sink_ids(sink)
    events, seen = [], set()
    q = ("select t.session_id, t.tool_call_id, t.tool_call_json,"
         "       t.tool_call_update_json, s.last_activity_at"
         "  from tool_call_state t"
         "  join sessions s on s.id = t.session_id")
    for sid, cid, cj, uj, last_act in db.execute(q):
        try:
            call = json.loads(cj) if cj else {}
            upd = json.loads(uj) if uj else None
        except Exception:
            continue
        eid = f"devin:{HOST}:{sid}:{cid}"
        if eid in have or eid in seen:
            continue
        seen.add(eid)
        ok, err = _verdict(upd)
        events.append({
            "v": SCHEMA_V, "event": "tool_call", "event_id": eid,
            "lane": "devin", "host": HOST, "session": sid,
            "tool": _tool_name(call, upd or {}),
            "ts": iso(last_act), "latency_ms": None,
            "ok": ok, "error_type": err,
        })
    n = append_events(events, sink)
    return {"emitted": n, "skipped_existing": len(have & seen),
            "scanned": len(seen), "sink": str(sink)}


# ------------------------------------------------------------------ census

def _census_local(paths: list[Path], cutoff: float) -> dict:
    """Aggregate canonical events from local JSONL files."""
    out = {}
    for p in paths:
        try:
            f = p.open(errors="replace")
        except OSError:
            continue
        with f:
            for line in f:
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if ev.get("event") != "tool_call":
                    continue
                ts = ev.get("ts") or ""
                try:
                    ep = datetime.fromisoformat(ts).timestamp()
                except Exception:
                    continue
                if ep < cutoff:
                    continue
                lane = ev.get("lane") or "?"
                tool = ev.get("tool") or "?"
                slot = out.setdefault(lane, {}).setdefault(
                    tool, {"calls": 0, "ok": 0, "fails": 0,
                           "errors": {}, "lat_ms": []})
                slot["calls"] += 1
                if ev.get("ok"):
                    slot["ok"] += 1
                else:
                    slot["fails"] += 1
                    et = ev.get("error_type") or "unknown"
                    slot["errors"][et] = slot["errors"].get(et, 0) + 1
                lm = ev.get("latency_ms")
                if isinstance(lm, (int, float)):
                    slot["lat_ms"].append(int(lm))
    return out


_CENSUS_REMOTE = r'''
import json, sys, time
from datetime import datetime
from pathlib import Path
days = float(sys.argv[1])
paths = [Path(p).expanduser() for p in sys.argv[2:]]
cutoff = time.time() - days * 86400
out = {}
for p in paths:
    try:
        fh = p.open(errors="replace")
    except OSError:
        continue
    with fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") != "tool_call":
                continue
            try:
                ep = datetime.fromisoformat(ev.get("ts") or "").timestamp()
            except Exception:
                continue
            if ep < cutoff:
                continue
            lane = ev.get("lane") or "?"; tool = ev.get("tool") or "?"
            s = out.setdefault(lane, {}).setdefault(
                tool, {"calls":0,"ok":0,"fails":0,"errors":{},"lat_ms":[]})
            s["calls"] += 1
            if ev.get("ok"): s["ok"] += 1
            else:
                s["fails"] += 1
                et = ev.get("error_type") or "unknown"
                s["errors"][et] = s["errors"].get(et,0)+1
            lm = ev.get("latency_ms")
            if isinstance(lm,(int,float)): s["lat_ms"].append(int(lm))
print(json.dumps(out))
'''


def _merge(dst: dict, src: dict) -> None:
    for lane, tools in src.items():
        for tool, s in tools.items():
            d = dst.setdefault(lane, {}).setdefault(
                tool, {"calls": 0, "ok": 0, "fails": 0,
                       "errors": {}, "lat_ms": []})
            d["calls"] += s["calls"]; d["ok"] += s["ok"]
            d["fails"] += s["fails"]
            for k, v in (s.get("errors") or {}).items():
                d["errors"][k] = d["errors"].get(k, 0) + v
            d["lat_ms"].extend(s.get("lat_ms") or [])


def _finalize(agg: dict) -> dict:
    """lat_ms lists -> avg/p95; drop the raw list."""
    for lane, tools in agg.items():
        for tool, s in tools.items():
            lat = sorted(s.pop("lat_ms", []))
            s["latency_ms_avg"] = round(sum(lat) / len(lat), 1) if lat else None
            s["latency_ms_p95"] = lat[int(0.95 * (len(lat) - 1))] if lat else None
            s["error_rate"] = round(s["fails"] / s["calls"], 4) \
                if s["calls"] else 0.0
    return agg


def census(days: int, hosts: list[str], sink: Path = DEFAULT_SINK) -> dict:
    cutoff = time.time() - days * 86400
    agg: dict = {}
    local_host = HOST
    per_host = {}
    for host in hosts or [local_host]:
        if host == local_host:
            part = _census_local([sink], cutoff)
            _merge(agg, part)
            per_host[host] = {"sink": str(sink), "events":
                              sum(t["calls"] for l in part.values()
                                  for t in l.values())}
            continue
        ssh_host = host.replace("_", "-")
        remote_sink = str(sink)
        p = subprocess.run(SSH + [ssh_host, "python3 -", str(days),
                                  remote_sink],
                           input=_CENSUS_REMOTE, capture_output=True,
                           text=True, timeout=120)
        try:
            part = json.loads(p.stdout.strip().splitlines()[-1])
        except Exception:
            per_host[host] = {"error": (p.stderr or p.stdout)[:200]}
            continue
        _merge(agg, part)
        per_host[host] = {"events":
                          sum(t["calls"] for l in part.values()
                              for t in l.values())}
    return {"window_days": days, "sink": str(sink),
            "per_host": per_host,
            "by_lane": _finalize(agg)}


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("emit-devin", help="export devin sessions.db "
                                          "tool calls to the sink")
    e.add_argument("--db", default=str(DEVIN_DB))
    e.add_argument("--sink", default=str(DEFAULT_SINK))
    e.add_argument("--full", action="store_true",
                   help="ignore existing sink ids (re-emit everything)")
    c = sub.add_parser("census", help="aggregate the tool-call sink")
    c.add_argument("--days", type=float, default=14)
    c.add_argument("--hosts", default=HOST,
                   help="comma-separated hosts (default: this host)")
    c.add_argument("--sink", default=str(DEFAULT_SINK))
    args = ap.parse_args()

    if args.cmd == "emit-devin":
        res = emit_devin(Path(args.db).expanduser(),
                         Path(args.sink).expanduser(), args.full)
        print(json.dumps(res, indent=2))
        return 0 if "error" not in res else 1

    if args.cmd == "census":
        hosts = [h.strip() for h in args.hosts.split(",") if h.strip()]
        res = census(args.days, hosts, Path(args.sink).expanduser())
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
