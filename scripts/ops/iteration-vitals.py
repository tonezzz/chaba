#!/usr/bin/env python3
"""iteration-vitals.py — "is the ansible iteration loop healthy" snapshot.

Reads the per-lane state files co-located on this host and writes
~/.local/state/iteration-vitals.json. Designed for tony-dell, where all
three lanes keep state: converge-check census, devin-triage streaks,
dispatch-iteration ledger. Missing sources degrade honestly, never fatal.

Lanes:
  converge_census   ~/.local/state/converge-check.json state["census"]
                    + live census_pairs() tier mix (imported from
                    scripts/ops/converge_census.py — static scan)
  devin_triage      ~/.local/state/devin-triage/state.json
  dispatch_iter     ~/.local/state/dispatch-iteration/latest.json

Verdicts: ok / degraded / down per lane, rolled into an overall
verdict + reasons. --emit-inbox POSTs focus-inbox entries (board-api
/inbox, MEM-3888 contract) for degraded/down lanes — deduped by a
signature stored in the snapshot itself: re-emit on signature change
or after 24h, silent while unchanged.

Job: ssot.jobs.yml iteration-vitals (tony_dell, hourly).

TESTING WARNING: never pass --emit-inbox from a workstation — the
board-api fallback chain finds the LIVE tailnet endpoint and files
real inbox entries (learned 2026-01-01, twice). Test without the flag;
the snapshot write is the safe path.
"""

import json
import os
import sys
import tempfile
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
STATE_DIR = Path(os.environ.get(
    "ITER_VITALS_DIR", HOME / ".local/state/iteration-vitals")).expanduser()
OUT = STATE_DIR / "latest.json"

LOOP_STALE_H = {          # max acceptable age of each lane's evidence
    "converge_census": 36,     # daily 07:17 job + margin
    "devin_triage": 8,         # 4x daily
    "dispatch_iter": 3,        # hourly dry-run + margin
}


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None
    except Exception:
        return None


def _age_h(ts) -> float | None:
    if not ts:
        return None
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 3600
    except Exception:
        return None


def _file_age_h(path: Path) -> float | None:
    try:
        return (datetime.now().timestamp() - path.stat().st_mtime) / 3600
    except OSError:
        return None


def lane_converge_census() -> dict:
    lane = {"state": str(HOME / ".local/state/converge-check.json")}
    st = _read_json(Path(lane["state"]))
    cen = (st or {}).get("census") or {}
    now = datetime.now().timestamp()
    statuses = Counter()
    deferred = promoted = drift = 0
    for rec in cen.values():
        if not isinstance(rec, dict):
            continue
        statuses[rec.get("last_status") or "?"] += 1
        if (rec.get("next_retry") or 0) > now:
            deferred += 1
        if rec.get("promoted"):
            promoted += 1
        if rec.get("last_status") == "drift":
            drift += 1
    lane.update({
        "attempted_pairs": len(cen),
        "by_status": dict(statuses),
        "deferred": deferred,
        "promoted": promoted,
        "drift_pairs": drift,
        "last_run_age_h": round(_age_h((st or {}).get("last_run")), 1)
        if (st or {}).get("last_run") else None,
    })
    # live census tier mix — static scan, ~seconds
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import converge_census
        pairs = converge_census.census_pairs()
        lane["census_total"] = len(pairs)
        lane["census_by_tier"] = dict(Counter(p["tier"] for p in pairs))
        lane["coverage_pct"] = round(
            100 * len({f"{p['playbook']}@{p['host']}"
                       for p in pairs} & set(cen)) / max(len(pairs), 1), 1)
    except Exception as e:
        lane["census_error"] = str(e)[:160]
    lane["verdict"], lane["reasons"] = _verdict(
        "converge_census", lane)
    return lane


def lane_devin_triage() -> dict:
    path = HOME / ".local/state/devin-triage/state.json"
    lane = {"state": str(path)}
    st = _read_json(path)
    hosts = (st or {}).get("hosts") or {}
    bad = {h: {"sig": r.get("sig"), "streak": r.get("streak"),
               "notified": bool(r.get("notified_sig"))}
           for h, r in hosts.items()
           if isinstance(r, dict) and r.get("sig") != "HEALTHY"}
    lane.update({
        "hosts_tracked": len(hosts),
        "non_healthy": bad,
        "state_age_h": round(_file_age_h(path), 1)
        if path.exists() else None,
    })
    lane["verdict"], lane["reasons"] = _verdict("devin_triage", lane)
    return lane


def lane_dispatch_iter() -> dict:
    path = HOME / ".local/state/dispatch-iteration/latest.json"
    lane = {"state": str(path)}
    d = _read_json(path)
    if d:
        plan = ((d.get("decision") or {}).get("plan")) or []
        lane.update({
            "at": d.get("at"),
            "mode": d.get("mode"),
            "iteration": d.get("iteration"),
            "tick_age_h": round(_age_h(d.get("at")), 2)
            if d.get("at") else None,
            "plan_size": len(plan),
            "verdicts": dict(Counter(p.get("verdict") for p in plan)),
            "actuation_results": len(
                (d.get("actuation") or {}).get("results") or []),
        })
    else:
        lane["tick_age_h"] = round(_file_age_h(path), 1) \
            if path.exists() else None
    lane["verdict"], lane["reasons"] = _verdict("dispatch_iter", lane)
    return lane


def _verdict(lane_name: str, lane: dict) -> tuple[str, list]:
    reasons = []
    age_key = {"converge_census": "last_run_age_h",
               "devin_triage": "state_age_h",
               "dispatch_iter": "tick_age_h"}[lane_name]
    age = lane.get(age_key)
    if age is None:
        return "down", ["no state file — lane never ran here"]
    if age > LOOP_STALE_H[lane_name]:
        reasons.append(f"stale: {age_key}={age}h > {LOOP_STALE_H[lane_name]}h")
    if lane_name == "converge_census":
        attempted = lane.get("attempted_pairs") or 0
        errs = (lane.get("by_status") or {}).get("error", 0)
        if attempted and errs / attempted > 0.5:
            reasons.append(f"error-heavy: {errs}/{attempted} pairs")
    elif lane_name == "dispatch_iter":
        if not lane.get("plan_size"):
            reasons.append("latest tick produced empty plan")
    return ("degraded" if reasons else "ok"), reasons


RANK = {"ok": 0, "degraded": 1, "down": 2}


def _post_inbox(base: str, label: str, text: str, priority: str) -> bool:
    body = json.dumps({
        "label": label, "text": text, "priority": priority,
        "tags": ["iteration", "vitals", "ansible"],
        "session": "iteration-vitals", "owner": "tony",
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/inbox", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True
    except Exception as e:
        print(f"inbox POST failed ({label}): {e}")
        return False


def _board_api() -> str | None:
    env = os.environ.get("BOARD_API")
    candidates = [env] if env else []
    candidates += ["http://127.0.0.1:8787",
                   "https://idc03.taila0626a.ts.net:10000"]
    for base in candidates:
        try:
            with urllib.request.urlopen(base.rstrip("/") + "/health",
                                        timeout=5) as r:
                if r.status == 200:
                    return base.rstrip("/")
        except Exception:
            continue
    return None


def main() -> int:
    emit = "--emit-inbox" in sys.argv
    lanes = {
        "converge_census": lane_converge_census(),
        "devin_triage": lane_devin_triage(),
        "dispatch_iter": lane_dispatch_iter(),
    }
    overall = "ok"
    reasons = []
    for name, lane in lanes.items():
        if RANK.get(lane["verdict"], 0) > RANK[overall]:
            overall = lane["verdict"]
        for r in lane["reasons"]:
            reasons.append(f"{name}: {r}")

    prev = _read_json(OUT) or {}
    prev_emit = prev.get("emit") or {}
    snap = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": os.uname().nodename,
        "verdict": overall,
        "reasons": reasons,
        "lanes": lanes,
        "emit": dict(prev_emit),
    }
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(STATE_DIR), prefix=".v-",
                                   suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(snap, f, indent=1)
        os.replace(tmp, OUT)
    except Exception as e:
        print(f"vitals write failed: {e}")

    print(f"iteration-vitals: {overall} — "
          + ("; ".join(reasons) if reasons else "all lanes ok"))

    if not emit:
        return 0
    degraded = {n: l for n, l in lanes.items()
                if l["verdict"] != "ok"}
    if not degraded:
        return 0
    base = _board_api()
    if not base:
        print("vitals: board-api unreachable — signals dropped")
        return 0
    now_ts = datetime.now().timestamp()
    emit_state = dict(prev_emit)
    for name, lane in degraded.items():
        sig = f"{lane['verdict']}|" + "|".join(lane["reasons"])
        last = emit_state.get(name) or {}
        if last.get("sig") == sig and \
                now_ts - float(last.get("ts") or 0) < 86400:
            continue  # same degradation already reported <24h ago
        pri = "high" if lane["verdict"] == "down" else "medium"
        detail = "; ".join(lane["reasons"]) or "lane degraded"
        text = (f"iteration-vitals {name}: {lane['verdict']} — {detail}. "
                f"Snapshot: ~/.local/state/iteration-vitals/latest.json")
        if _post_inbox(base, f"iteration-vitals-{name}", text, pri):
            emit_state[name] = {"sig": sig, "ts": now_ts}
            print(f"inbox signal filed: iteration-vitals-{name} ({pri})")
    snap["emit"] = emit_state
    try:
        fd, tmp = tempfile.mkstemp(dir=str(STATE_DIR), prefix=".v-",
                                   suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(snap, f, indent=1)
        os.replace(tmp, OUT)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never fail the job
        print(f"iteration-vitals: unexpected error (non-fatal): {e}")
        sys.exit(0)
