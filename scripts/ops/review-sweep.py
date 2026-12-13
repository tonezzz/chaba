#!/usr/bin/env python3
"""review-sweep — re-verify mechanical review-column cards, close proven ones.

The verify-closeout pipeline (OPS-1893) only covers dispatch cards carrying a
structured verify: block. Alert/digest cards (disk-auto-*, and future
mechanical types) sit in review forever because nothing re-checks whether
their condition still holds. This job is the missing adjudication layer for
the mechanical subset.

v1 scope: disk-auto-<host>-<mount> cards only.
  * probe `df -Pk <mount>` on the card's host (ssh BatchMode, 5s timeout;
    the local host probes directly)
  * CLEAR  = used% < REVIEW_SWEEP_CLEAR_PCT (default 85) AND avail >
    REVIEW_SWEEP_MIN_FREE_GIB (default 15)  -> close card -> done with an
    evidence comment (the df line)
  * still-bad / unreachable -> stay in review; a comms note is posted only
    when the verdict CHANGES vs the state file (no daily nagging)
  * anything unparsable or non-disk-auto -> skipped, counted

Non-goals: feature cards, converge-digests, runner/job-health cards — those
need judgment or richer probes; they stay for humans/dispatch.

State: ~/.local/state/review-sweep.json  {card_id: {verdict, pct, at}}
Env:   BOARD_API (default http://127.0.0.1:8787), REVIEW_SWEEP_DRY_RUN=1,
       REVIEW_SWEEP_CLEAR_PCT, REVIEW_SWEEP_MIN_FREE_GIB,
       REVIEW_SWEEP_CARD_GLOB (default <repo>/docs/ssot/kanban/cards/disk-auto-*.yml)

Runs from the exec checkout on idc03 (review-sweep.timer, every 6h) so card
files reflect the served tree after kanban-commit/repo-sync.
"""
from __future__ import annotations

import glob
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE = Path(os.environ.get(
    "REVIEW_SWEEP_STATE",
    str(Path.home() / ".local" / "state" / "review-sweep.json")))
DRY = os.environ.get("REVIEW_SWEEP_DRY_RUN") == "1"
CLEAR_PCT = float(os.environ.get("REVIEW_SWEEP_CLEAR_PCT", "85"))
MIN_FREE_GIB = float(os.environ.get("REVIEW_SWEEP_MIN_FREE_GIB", "15"))
SSH_TIMEOUT = "5"
# The job runs on idc03 — probe locally only when the card's host IS this
# machine (runtime hostname), via ssh everywhere else. A static allowlist
# would let a dry-run from another host mistake the controller's disk for
# the card host's (false-clear risk).
LOCAL_NAMES = {socket.gethostname().split(".")[0]}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def api_post(path: str, payload: dict):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(state: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True))


def card_globs() -> list[str]:
    pat = os.environ.get(
        "REVIEW_SWEEP_CARD_GLOB",
        str(REPO / "docs/ssot/kanban/cards/disk-auto-*.yml"))
    return sorted(glob.glob(pat))


def parse_disk_card(cid: str, card: dict):
    """-> (host, mount) or None. Mount comes from the brief's parens
    '(<mount>)'; host is the id middle with the mount slug stripped."""
    text = " ".join(str(card.get(k) or "")
                    for k in ("title", "brief"))
    m = re.search(r"\((/[^)]*)\)", text)
    if not m:
        return None
    mount = m.group(1)
    slug = "root" if mount == "/" else mount.strip("/").replace("/", "-")
    prefix = "disk-auto-"
    suffix = f"-{slug}"
    if not (cid.startswith(prefix) and cid.endswith(suffix)):
        return None
    host = cid[len(prefix):-len(suffix)]
    return host, mount


def probe_df(host: str, mount: str):
    """-> (used_pct:int, avail_gib:float) or None on failure."""
    if host in LOCAL_NAMES:
        cmd = ["df", "-Pk", mount]
    else:
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_TIMEOUT}",
               host, f"df -Pk {mount}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0 or len(r.stdout.splitlines()) < 2:
        return None
    parts = r.stdout.splitlines()[1].split()
    # df -Pk cols: Filesystem 1024-blocks Used Available Capacity Mounted
    try:
        used_pct = int(parts[4].rstrip("%"))
        avail_gib = round(int(parts[3]) / 1048576, 1)
    except (IndexError, ValueError):
        return None
    return used_pct, avail_gib


def verdict(used_pct: int, avail_gib: float) -> str:
    return "clear" if (used_pct < CLEAR_PCT
                       and avail_gib > MIN_FREE_GIB) else "bad"


def comment(card_id: str, text: str):
    # board-api ACTORS = {devin, ada, chaba, tony} — 'review-sweep' is not a
    # valid from; the sweep prefix in the text carries attribution.
    if DRY:
        print(f"  [dry] comment {card_id}: {text[:90]}")
        return
    try:
        api_post("/comment", {"id": card_id, "from": "chaba",
                              "text": text})
    except Exception as e:
        print(f"  comment failed {card_id}: {e}", file=sys.stderr)


def close_card(card_id: str) -> bool:
    if DRY:
        print(f"  [dry] close {card_id} -> done")
        return True
    try:
        api_post("/action", {"id": card_id, "from": "chaba",
                             "do": "close", "column": "done"})
        return True
    except Exception as e:
        print(f"  close failed {card_id}: {e}", file=sys.stderr)
        return False


def main() -> int:
    state = load_state()
    results = {"scanned": 0, "clear_closed": 0, "bad": 0,
               "unreachable": 0, "skipped": 0}
    changed = False

    for path in card_globs():
        try:
            card = yaml.safe_load(open(path))
        except Exception:
            results["skipped"] += 1
            continue
        if not isinstance(card, dict) or card.get("column") != "review":
            continue
        cid = card.get("id") or Path(path).stem
        results["scanned"] += 1

        parsed = parse_disk_card(cid, card)
        if not parsed:
            results["skipped"] += 1
            continue
        host, mount = parsed

        probe = probe_df(host, mount)
        if probe is None:
            v = "unreachable"
            detail = ""
        else:
            used_pct, avail_gib = probe
            v = verdict(used_pct, avail_gib)
            detail = f"{mount} {used_pct}% used, {avail_gib}GiB free"

        prev = state.get(cid, {}).get("verdict")
        entry = {"verdict": v, "at": _now()}
        if probe is not None:
            entry["pct"] = probe[0]
            entry["avail_gib"] = probe[1]
        state[cid] = entry
        changed = True

        if v == "clear":
            if close_card(cid):
                results["clear_closed"] += 1
                comment(cid,
                        f"review-sweep: condition cleared — {detail} "
                        f"(bars: <{CLEAR_PCT}% used AND >{MIN_FREE_GIB}GiB free). "
                        f"Closing; disk-trend-watch remains the alert path.")
            else:
                results["bad"] += 1
        elif v == "bad":
            results["bad"] += 1
            if prev != "bad":
                comment(cid,
                        f"review-sweep: still pressured — {detail}. "
                        f"Card stays in review.")
        else:
            results["unreachable"] += 1
            if prev != "unreachable":
                comment(cid,
                        f"review-sweep: cannot probe {host}:{mount} "
                        f"(ssh/local df failed) — leaving in review.")

    if changed and not DRY:
        save_state(state)
    print("review-sweep:", json.dumps(results, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
