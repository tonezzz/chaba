#!/usr/bin/env python3
"""Batch read-only timer-alert triage using ansible/playbooks/triage-timer-alert.yml.

Scans docs/ssot/kanban/cards/timer-alert-*.yml, extracts host/unit/card_id, and
runs the evidence playbook. Default is dry-run.

Usage:
  triage-timer-alert-batch.py [--run] [--host HOST] [--card CARD_ID] [--limit N]
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CARDS = ROOT / "docs/ssot/kanban/cards"
PLAYBOOK = ROOT / "ansible/playbooks/triage-timer-alert.yml"
ANSIBLE_DIR = ROOT / "ansible"


def parse_card(path: Path) -> dict | None:
    try:
        d = yaml.safe_load(path.read_text()) or {}
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    cid = str(d.get("id") or path.stem)
    if not cid.startswith("timer-alert-"):
        return None
    if d.get("column") == "done":
        return None
    note = str(d.get("note") or "") + "\n" + "\n".join(
        str(c.get("text") or "") for c in (d.get("comms") or []) if isinstance(c, dict))
    m = re.search(r"of `([^`]+\.service)` on `([^`]+)`", note)
    unit = m.group(1) if m else None
    host = m.group(2) if m else None
    if not unit or not host:
        # fallback: timer-alert-<host>-<rest>
        rest = cid[len("timer-alert-"):]
        parts = rest.split("-")
        # heuristic: try known host prefixes
        for n in (2, 1, 3):
            h = "-".join(parts[:n])
            u = "-".join(parts[n:])
            if h and u:
                host = host or h
                unit = unit or (u + ".service")
                break
    return {
        "card_id": cid,
        "host": host,
        "unit": unit,
        "column": d.get("column"),
        "title": d.get("title"),
        "path": str(path),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true", help="Execute playbook (default: dry-run)")
    ap.add_argument("--host", help="Only this host")
    ap.add_argument("--card", help="Only this card id")
    ap.add_argument("--limit", type=int, default=0, help="Max cards to process")
    args = ap.parse_args()

    cards = []
    for p in sorted(CARDS.glob("timer-alert-*.yml")):
        c = parse_card(p)
        if not c or not c.get("host") or not c.get("unit"):
            continue
        if args.host and c["host"] != args.host:
            continue
        if args.card and c["card_id"] != args.card:
            continue
        cards.append(c)
    if args.limit and args.limit > 0:
        cards = cards[:args.limit]

    if not cards:
        print("No matching timer-alert cards found.")
        return 0

    for c in cards:
        cmd = [
            "ansible-playbook", str(PLAYBOOK),
            "-e", f"target_host={c['host']}",
            "-e", f"unit={c['unit']}",
            "-e", f"card_id={c['card_id']}",
        ]
        print(f"{'[DRY]' if not args.run else '[RUN]'} {c['card_id']} host={c['host']} unit={c['unit']} column={c.get('column')}")
        if args.run:
            r = subprocess.run(cmd, cwd=str(ANSIBLE_DIR))
            if r.returncode != 0:
                print(f"WARN: playbook failed for {c['card_id']} rc={r.returncode}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
