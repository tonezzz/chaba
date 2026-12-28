#!/usr/bin/env python3
"""lane-idle-check — alert when the staged opencode lane is idle while
eligible cards wait (AUD-3565).

The 2026-12-28 gap: metrics.jsonl went silent Dec 25-28 because the
Devin quota wall starved the queue — the lane had capacity (4 hosts at
S3) and eligible work existed, but nothing routed to it and no signal
surfaced for ~3 days.

Verdict (exit 0 = healthy, exit 2 = idle-alert condition):
  - eligible_waiting > 0  (queued cards routed to the opencode lane)
  - every pool host's newest lane activity older than --idle-s
    (metrics.jsonl newest record, else newest heartbeat mtime)
  - at least one pool host at stage >= S1 and not killed

Usage:
  lane-idle-check.py [--idle-s 14400] [--json]
  lane-idle-check.py --post <card-id>   # comment the verdict on a card

Pool membership mirrors dispatch_repos.STAGED_LANE_HOSTS +
OPENCODE_STAGED_LANE_HOSTS env override. Runs from any host with
board-api + ssh reachability to the pool (designed for idc03).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BOARD_API = os.environ.get(
    "BOARD_API_URL",
    "https://tony-dell.taila0626a.ts.net/apps/board-api")
# mirror of dispatch_repos.STAGED_LANE_HOSTS — keep in sync
STAGED_LANE_HOSTS = frozenset({"idc02", "con01", "mn01", "tony-omen"})
STAGE_ORDER = ["S0", "S1", "S2", "S3", "S4", "S5"]

# one ssh round-trip per host: stage + newest metric/heartbeat ages
HOST_PROBE = r'''
import json, os, time
from datetime import datetime
from pathlib import Path
sd = Path.home() / ".local/state/opencode-lane"
out = {"stage": "S0", "metric_age_s": None, "hb_age_s": None,
       "killed": False}
try:
    st = json.loads((sd / "stage.json").read_text())
    out["stage"] = st.get("current_stage", "S0")
except Exception:
    pass
try:
    if os.environ.get("OPENCODE_LANE_KILL") or (sd / "kill.json").is_file():
        out["killed"] = True
except Exception:
    pass
now = time.time()
try:
    lines = (sd / "metrics.jsonl").read_text().strip().splitlines()
    if lines:
        at = json.loads(lines[-1]).get("at")
        ts = datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
        out["metric_age_s"] = round(now - ts)
except Exception:
    pass
try:
    hbs = list(sd.glob("heartbeat-*.json"))
    if hbs:
        out["hb_age_s"] = round(now - max(f.stat().st_mtime for f in hbs))
except Exception:
    pass
print(json.dumps(out))
'''


def api_get(path: str) -> dict:
    with urllib.request.urlopen(f"{BOARD_API}{path}", timeout=20) as r:
        return json.loads(r.read())


def api_post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        f"{BOARD_API}{path}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def pool_hosts() -> list[str]:
    raw = os.environ.get("OPENCODE_STAGED_LANE_HOSTS", "")
    if raw.strip():
        return [h.strip() for h in raw.split(",") if h.strip()]
    return sorted(STAGED_LANE_HOSTS)


def eligible_waiting(cards: list[dict]) -> list[str]:
    """Queued cards already routed to the opencode lane — staged
    envelope, executor pin, or free_lane classification."""
    out = []
    for c in cards:
        if c.get("column") != "queued":
            continue
        a = c.get("action") or {}
        if (a.get("lane_envelope") or a.get("executor") == "opencode"
                or a.get("lane") == "free_lane"):
            out.append(str(c.get("id")))
    return out


def probe_host(host: str) -> dict:
    try:
        r = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes",
             host, "python3", "-"],
            input=HOST_PROBE, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return {"host": host, "reachable": False,
                    "error": (r.stderr or "")[-200:]}
        d = json.loads(r.stdout.strip().splitlines()[-1])
        d["host"] = host
        d["reachable"] = True
        return d
    except Exception as e:
        return {"host": host, "reachable": False, "error": str(e)[:200]}


def lane_activity_age_s(host: dict) -> float | None:
    ages = [a for a in (host.get("metric_age_s"), host.get("hb_age_s"))
            if isinstance(a, (int, float))]
    return min(ages) if ages else None


def evaluate(idle_s: float) -> dict:
    cards = (api_get("/cards") or {}).get("cards") or []
    waiting = eligible_waiting(cards)
    hosts = [probe_host(h) for h in pool_hosts()]
    capable = [h for h in hosts
               if h.get("reachable") and not h.get("killed")
               and STAGE_ORDER.index(h.get("stage", "S0")) >= 1]
    ages = {h["host"]: lane_activity_age_s(h) for h in capable}
    newest = min((a for a in ages.values() if a is not None),
                 default=None)
    idle = bool(waiting) and bool(capable) and (
        newest is None or newest > idle_s)
    return {"at": datetime.now(timezone.utc).isoformat(),
            "idle_alert": idle, "idle_s": idle_s,
            "eligible_waiting": waiting,
            "pool": hosts,
            "newest_lane_activity_age_s": newest,
            "capable_hosts": [h["host"] for h in capable]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idle-s", type=float, default=4 * 3600)
    ap.add_argument("--post", metavar="CARD_ID",
                    help="comment the verdict on this card")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    v = evaluate(args.idle_s)
    if args.post:
        api_post("/comment", {
            "id": args.post, "from": "chaba",
            "text": ("lane-idle-check: " +
                     ("ALERT — " if v["idle_alert"] else "ok — ")
                     + f"eligible_waiting={len(v['eligible_waiting'])} "
                     f"newest_activity={v['newest_lane_activity_age_s']}s "
                     f"capable={v['capable_hosts']}")})
    print(json.dumps(v, indent=1) if args.json else
          f"idle_alert={v['idle_alert']} "
          f"waiting={len(v['eligible_waiting'])} "
          f"newest_activity_s={v['newest_lane_activity_age_s']}")
    return 2 if v["idle_alert"] else 0


if __name__ == "__main__":
    sys.exit(main())
