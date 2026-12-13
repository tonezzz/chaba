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
  emit-ada     export ada call-log function_call/function_result pairs
               (ada-voice on idc03, ada-dev on tony-omen) — pairs yield
               real latency_ms from the two line timestamps
  emit-ada-ocb export ada-control calls.jsonl entries (opencode bridge
               audit log) — self-contained lines, no pairing needed
  emit-opencode export opencode session-db tool calls — v1 `part`
               rows and v2 session_message assistant content[] tool
               parts, whichever schema the installed opencode writes
  census       aggregate the sink into per-lane/tool stats —
               the OPS-1925 dead-tools input
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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


# ------------------------------------------------------------------ ada lanes

def _parse_iso(s) -> datetime | None:
    """ISO-8601 parse tolerating '+0700' (calls.jsonl) and 'Z'."""
    if not s:
        return None
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # python<3.11 fromisoformat rejects a bare +-HHMM offset
    m = re.match(r"^(.*[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)"
                 r"([+-]\d{2})(\d{2})$", s)
    if m:
        s = f"{m.group(1)}{m.group(2)}:{m.group(3)}"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _norm_ts(s) -> str:
    """Canonical ISO-8601 ts for the event — normalizes '+0700'/'Z'
    variants so downstream fromisoformat (py3.10-safe) always parses.
    Keeps sub-second precision (latency math needs it)."""
    dt = _parse_iso(s)
    return dt.isoformat() if dt else iso(None)


def _ada_verdict(result) -> tuple[bool, str | None]:
    """(ok, error_type) from an ada function_result payload.

    The call-log stores the tool's raw result dict (or {"value": ...}
    for non-dict returns). ok:false — or an error field with no ok —
    is a tool-reported failure; anything else that produced a result
    completed.
    """
    if not isinstance(result, dict):
        return True, None
    if result.get("ok") is False or (
            result.get("ok") is None
            and (result.get("error") or result.get("errors"))):
        return False, "failed_status"
    return True, None


def _latency_ms(call_ev: dict, res_ev: dict | None) -> int | None:
    """result.ts - call.ts in ms; null when either clock is missing."""
    if not res_ev:
        return None
    c, r = _parse_iso(call_ev.get("ts")), _parse_iso(res_ev.get("ts"))
    if not c or not r:
        return None
    ms = int(round((r - c).total_seconds() * 1000))
    return ms if ms >= 0 else None


def _session_from(p: Path, ev: dict) -> str:
    session = str(ev.get("session_id") or "")
    if session:
        return session
    # filename is <day>-<session>.jsonl — strip the date prefix
    return re.sub(r"^\d{4}-\d{2}-\d{2}-", "", p.stem) or p.stem


def emit_ada(call_log_dir: Path, lane: str,
             sink: Path = DEFAULT_SINK, days: float = 14,
             grace_s: float = 1800) -> dict:
    """Export ada call-log function_call/function_result pairs.

    Source: <dir>/<day>-<session>.jsonl — every line already carries
    ts + session_id, so pairing call/result by id yields a real
    latency_ms (result.ts - call.ts) — better than the card's
    write-time ask, which assumed ts was missing.

    Calls with no result younger than grace_s are left for the next
    run; older ones emit as interrupted. Orphan results (their call
    fell outside the --days window) still emit with latency null.
    """
    root = Path(call_log_dir).expanduser()
    if not root.is_dir():
        return {"error": f"no call-log dir at {root}", "emitted": 0}
    cutoff = time.time() - days * 86400
    have = load_sink_ids(sink)
    events, seen = [], set()
    skipped_existing = 0
    scanned_files = 0
    now = time.time()

    def _emit(session: str, cid: str, tool: str, ts_ev: dict,
              ok: bool, err: str | None, lat: int | None) -> None:
        nonlocal skipped_existing
        eid = f"{lane}:{HOST}:{session}:{cid}"
        if eid in have or eid in seen:
            if eid in have:
                skipped_existing += 1
            return
        seen.add(eid)
        events.append({
            "v": SCHEMA_V, "event": "tool_call", "event_id": eid,
            "lane": lane, "host": HOST, "session": session,
            "tool": tool, "ts": _norm_ts(ts_ev.get("ts")),
            "latency_ms": lat, "ok": ok, "error_type": err,
        })

    # call ids are unique per call in production, but synthetic/test
    # sessions reuse one id — pair positionally (nth call <-> nth
    # result) and suffix the event_id ~i so nothing is undercounted.
    for p in sorted(root.glob("*.jsonl")):
        try:
            if p.stat().st_mtime < cutoff:
                continue
        except OSError:
            continue
        scanned_files += 1
        calls: dict[str, list] = {}
        results: dict[str, list] = {}
        try:
            fh = p.open(errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                kind = ev.get("event")
                if kind not in ("function_call", "function_result"):
                    continue
                cid = str(ev.get("id") or "")
                if not cid:
                    cid = "h" + hashlib.sha1(
                        line.encode()).hexdigest()[:12]
                slot = calls if kind == "function_call" else results
                slot.setdefault(cid, []).append(ev)
        for cid, clist in calls.items():
            rlist = results.get(cid, [])
            for i, call in enumerate(clist):
                ecid = cid if i == 0 else f"{cid}~{i}"
                session = _session_from(p, call)
                tool = str(call.get("name") or "?")
                res = rlist[i] if i < len(rlist) else None
                if res is not None:
                    ok, err = _ada_verdict(res.get("result"))
                    lat = _latency_ms(call, res)
                else:
                    cts = _parse_iso(call.get("ts"))
                    if cts and (now - cts.timestamp()) < grace_s:
                        continue  # still in flight — next run pairs it
                    ok, err, lat = False, "interrupted", None
                _emit(session, ecid, tool, call, ok, err, lat)
        for cid, rlist in results.items():
            clist = calls.get(cid, [])
            for i, res in enumerate(rlist):
                if i < len(clist):
                    continue
                ecid = cid if i == 0 else f"{cid}~{i}"
                session = _session_from(p, res)
                ok, err = _ada_verdict(res.get("result"))
                _emit(session, ecid, str(res.get("name") or "?"),
                      res, ok, err, None)
    n = append_events(events, sink)
    return {"emitted": n, "skipped_existing": skipped_existing,
            "scanned_files": scanned_files, "sink": str(sink)}


def emit_ada_ocb(audit_dir: Path, sink: Path = DEFAULT_SINK) -> dict:
    """Export ada-control calls.jsonl entries as ada-ocb events.

    Each line is self-contained (ts, tool, elapsed_s, ok|error) — no
    pairing needed. event_id hashes the raw line so replays dedupe and
    log rotation can't collide. Payload fields (args, result_preview)
    are never copied into events — names + status only.
    """
    root = Path(audit_dir).expanduser()
    if root.is_dir():
        paths = sorted(root.glob("calls.jsonl*"))
    elif root.name.startswith("calls.jsonl"):
        paths = [root]
    else:
        paths = []
    if not paths:
        return {"error": f"no calls.jsonl under {root}", "emitted": 0}
    have = load_sink_ids(sink)
    events, seen = [], set()
    skipped_existing = 0
    lines_seen = 0
    for path in paths:
        try:
            fh = path.open(errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                lines_seen += 1
                try:
                    entry = json.loads(raw)
                except Exception:
                    continue
                tool = entry.get("tool")
                if not tool:
                    continue  # startup markers etc.
                eid = (f"ada-ocb:{HOST}:ocb:"
                       f"{hashlib.sha1(raw.encode()).hexdigest()[:16]}")
                if eid in have or eid in seen:
                    if eid in have:
                        skipped_existing += 1
                    continue
                seen.add(eid)
                if entry.get("error"):
                    ok, err = False, "unknown"
                elif entry.get("ok") is False:
                    ok, err = False, "failed_status"
                else:
                    ok, err = True, None
                lat = None
                try:
                    lat = int(round(float(entry["elapsed_s"]) * 1000))
                except (KeyError, TypeError, ValueError):
                    pass
                events.append({
                    "v": SCHEMA_V, "event": "tool_call",
                    "event_id": eid, "lane": "ada-ocb", "host": HOST,
                    "session": "ocb",
                    "tool": str(tool),
                    "ts": _norm_ts(entry.get("ts")),
                    "latency_ms": lat, "ok": ok,
                    "error_type": err,
                })
    n = append_events(events, sink)
    return {"emitted": n, "skipped_existing": skipped_existing,
            "scanned_lines": lines_seen, "sink": str(sink)}


# ------------------------------------------------------------------ opencode

# opencode session store (~/.local/share/opencode/opencode.db) carries
# tool calls in TWO schemas depending on the installed version:
#   v1: `part` rows whose data JSON has type=="tool" — fields
#       tool/callID/state.{status,input,time.{start,end},error}
#   v2: `session_message` rows type=="assistant" whose data.content[]
#       holds {type:"tool", id, name, state:{status,input,error{type,
#       message}}, time:{created,ran,completed}} — all ms epochs
# Both are post-hoc (the runtime writes them), so a still-running call
# younger than grace_s is deferred; older ones emit interrupted.
_OC_DENY_RE = re.compile(r"prevents you from using this|permission",
                         re.IGNORECASE)


def _oc_ms_iso(ms) -> str | None:
    try:
        return iso(float(ms) / 1000.0)
    except (TypeError, ValueError):
        return None


def _oc_verdict(status: str, err_obj, now_ms: float,
                ts_ms: float | None, grace_ms: float) -> tuple:
    """(emit?, ok, error_type) for one opencode tool state."""
    if status == "completed":
        return True, True, None
    if status == "error":
        et = "failed_status"
        blob = ""
        if isinstance(err_obj, dict):
            blob = f"{err_obj.get('type') or ''} {err_obj.get('message') or ''}"
            if str(err_obj.get("type") or "").startswith("permission"):
                et = "denied"
        else:
            blob = str(err_obj or "")
        if et == "failed_status" and _OC_DENY_RE.search(blob):
            et = "denied"
        return True, False, et
    # running/pending/unknown — defer young calls, stale ones interrupted
    if ts_ms and (now_ms - ts_ms) < grace_ms:
        return False, False, None
    return True, False, "interrupted"


def emit_opencode(db_path: Path, sink: Path = DEFAULT_SINK,
                  days: float = 30, grace_s: float = 7200) -> dict:
    """Export opencode tool calls (v1 `part` + v2 `session_message`).

    Names + status only — state.input/output payloads are never copied
    into events (secret-scrubbing rule). latency_ms comes from the
    recorded start/end (or ran/completed) timestamps when present.
    """
    db_path = Path(db_path).expanduser()
    if not db_path.exists():
        return {"error": f"no opencode.db at {db_path}", "emitted": 0}
    cutoff_ms = (time.time() - days * 86400) * 1000 if days else 0
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    tables = {r[0] for r in db.execute(
        "select name from sqlite_master where type='table'")}
    have = load_sink_ids(sink)
    events, seen = [], set()
    skipped_existing = scanned = deferred = 0
    now_ms = time.time() * 1000
    grace_ms = grace_s * 1000

    def _emit(session: str, cid: str, tool: str, ts_ms,
              lat_ms, ok: bool, err) -> None:
        nonlocal skipped_existing
        if not cid:
            cid = "h" + hashlib.sha1(
                f"{session}|{tool}|{ts_ms}".encode()).hexdigest()[:16]
        eid = f"opencode:{HOST}:{session}:{cid}"
        if eid in have or eid in seen:
            if eid in have:
                skipped_existing += 1
            return
        seen.add(eid)
        events.append({
            "v": SCHEMA_V, "event": "tool_call", "event_id": eid,
            "lane": "opencode", "host": HOST, "session": session,
            "tool": str(tool or "?"), "ts": _oc_ms_iso(ts_ms) or iso(None),
            "latency_ms": lat_ms, "ok": ok, "error_type": err,
        })

    # ---- v1 schema: part rows with data.type == "tool" ----
    if "part" in tables:
        q = ("select session_id, id, time_created, data from part"
             " where json_extract(data,'$.type')='tool'")
        if cutoff_ms:
            q += " and time_created >= ?"
        for sid, pid, tc, raw in db.execute(
                q, (cutoff_ms,) if cutoff_ms else ()):
            try:
                d = json.loads(raw)
            except Exception:
                continue
            scanned += 1
            st = d.get("state") or {}
            status = str(st.get("status") or "")
            tt = st.get("time") or {}
            start_ms = tt.get("start") or tc
            end_ms = tt.get("end")
            lat = int(end_ms - start_ms) \
                if isinstance(start_ms, (int, float)) \
                and isinstance(end_ms, (int, float)) else None
            emit, ok, err = _oc_verdict(
                status, st.get("error"), now_ms,
                start_ms if isinstance(start_ms, (int, float)) else tc,
                grace_ms)
            if not emit:
                deferred += 1
                continue
            cid = str(d.get("callID") or "") or (
                "h" + hashlib.sha1(f"{pid}|{raw[:200]}".encode()
                                   ).hexdigest()[:16])
            _emit(str(sid), cid, str(d.get("tool") or "?"),
                  start_ms, lat, ok, err)

    # ---- v2 schema: session_message assistant content[] tool parts ----
    if "session_message" in tables:
        q = ("select session_id, id, time_created, data from session_message"
             " where type='assistant'")
        if cutoff_ms:
            q += " and time_created >= ?"
        for sid, mid, tc, raw in db.execute(
                q, (cutoff_ms,) if cutoff_ms else ()):
            try:
                d = json.loads(raw)
            except Exception:
                continue
            content = d.get("content")
            if not isinstance(content, list):
                continue
            for idx, it in enumerate(content):
                if not isinstance(it, dict) or it.get("type") != "tool":
                    continue
                scanned += 1
                st = it.get("state") or {}
                status = str(st.get("status") or "")
                tt = it.get("time") or {}
                created = tt.get("created") or tc
                ran = tt.get("ran")
                completed = tt.get("completed")
                lat = None
                if isinstance(ran, (int, float)) \
                        and isinstance(completed, (int, float)):
                    lat = int(completed - ran)
                elif isinstance(created, (int, float)) \
                        and isinstance(completed, (int, float)):
                    lat = int(completed - created)
                emit, ok, err = _oc_verdict(
                    status, st.get("error"), now_ms,
                    created if isinstance(created, (int, float)) else tc,
                    grace_ms)
                if not emit:
                    deferred += 1
                    continue
                cid = str(it.get("id") or "")
                if not cid:
                    cid = f"{mid}:{idx}"
                _emit(str(sid), cid, str(it.get("name") or "?"),
                      created, lat, ok, err)
    db.close()
    n = append_events(events, sink)
    return {"emitted": n, "skipped_existing": skipped_existing,
            "scanned": scanned, "deferred": deferred,
            "v1": "part" in tables, "v2": "session_message" in tables,
            "sink": str(sink)}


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
    a = sub.add_parser("emit-ada", help="export ada call-log "
                                      "function_call/function_result "
                                      "pairs to the sink")
    a.add_argument("--lane", required=True,
                   help="lane name for events (ada-voice, ada-dev, ...)")
    a.add_argument("--dir", default="~/.local/share/ada/call-logs",
                   help="call-logs dir containing <day>-<session>.jsonl")
    a.add_argument("--days", type=float, default=14,
                   help="only scan files modified within N days")
    a.add_argument("--grace-s", type=float, default=1800,
                   help="unpaired calls younger than this are deferred")
    a.add_argument("--sink", default=str(DEFAULT_SINK))
    o = sub.add_parser("emit-ada-ocb", help="export ada-control "
                                          "calls.jsonl to the sink")
    o.add_argument("--dir", default="~/.local/share/ada-control",
                   help="ada-control audit dir (or the calls.jsonl file)")
    o.add_argument("--sink", default=str(DEFAULT_SINK))
    p = sub.add_parser("emit-opencode", help="export opencode session-db "
                                           "tool calls to the sink")
    p.add_argument("--db",
                   default="~/.local/share/opencode/opencode.db")
    p.add_argument("--days", type=float, default=30,
                   help="only scan rows created within N days (0 = all)")
    p.add_argument("--grace-s", type=float, default=7200,
                   help="non-final calls younger than this are deferred")
    p.add_argument("--sink", default=str(DEFAULT_SINK))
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

    if args.cmd == "emit-ada":
        res = emit_ada(Path(args.dir), args.lane,
                       Path(args.sink).expanduser(), args.days,
                       args.grace_s)
        print(json.dumps(res, indent=2))
        return 0 if "error" not in res else 1

    if args.cmd == "emit-ada-ocb":
        res = emit_ada_ocb(Path(args.dir), Path(args.sink).expanduser())
        print(json.dumps(res, indent=2))
        return 0 if "error" not in res else 1

    if args.cmd == "emit-opencode":
        res = emit_opencode(Path(args.db), Path(args.sink).expanduser(),
                            args.days, args.grace_s)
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
