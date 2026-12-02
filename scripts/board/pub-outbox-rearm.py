#!/usr/bin/env python3
"""Operator re-arm for dead-lettered publication deliveries.

Reads dead.jsonl, requires an explicit selector (--all, --event-id or
--sink), and re-POSTs the selected events through board-api /publish with a
FRESH event_id and idempotency_key. board-api dedupe only consults
delivered.json, so a dead-lettered event can be retried this way without a
code change. Dry-run by default; --apply performs the re-arm.

No direct wiki/upstream calls and no secrets are read or printed.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

STATE = Path(os.environ.get(
    "BOARD_API_PUB_STATE",
    str(Path.home() / ".local/state/board-api-publish")))
URL = os.environ.get("BOARD_API_URL", "http://127.0.0.1:8787").rstrip("/") + "/publish"
TIMEOUT = float(os.environ.get("PUB_DRAIN_CLIENT_TIMEOUT", "180"))

ap = argparse.ArgumentParser(description=__doc__)
sel = ap.add_mutually_exclusive_group(required=True)
sel.add_argument("--all", action="store_true", help="match every dead-lettered entry")
sel.add_argument("--event-id", help="match one event_id")
sel.add_argument("--sink", help="match a sink name (e.g. wiki-education)")
ap.add_argument("--apply", action="store_true", help="actually re-POST (default: dry run)")
args = ap.parse_args()

path = STATE / "dead.jsonl"
matched = []
for line in path.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    rec = json.loads(line)
    if args.event_id and rec.get("event_id") != args.event_id:
        continue
    if args.sink and rec.get("sink") != args.sink:
        continue
    matched.append(rec)

print(f"dead.jsonl={path} matched={len(matched)} mode="
      f"{'APPLY' if args.apply else 'DRY-RUN'}")
tag = time.strftime("%Y%m%dT%H%M%S")
for rec in matched:
    event = dict(rec.get("event") or {})
    if not isinstance(event, dict) or "kind" not in event:
        print("SKIP malformed:", rec.get("event_id"))
        continue
    event["event_id"] = f"{rec.get('event_id', 'evt')}-rearm-{tag}"
    event["idempotency_key"] = f"rearm-{uuid.uuid4().hex}"
    sinks = event.get("sinks") or [rec.get("sink")]
    event["sinks"] = [sinks] if isinstance(sinks, str) else sinks
    if not args.apply:
        print("DRY", event["event_id"], rec.get("sink"))
        continue
    req = urllib.request.Request(
        URL,
        data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            result = json.load(resp)
        print("RE-ARMED", event["event_id"], rec.get("sink"),
              json.dumps(result.get("receipts", {}), ensure_ascii=False)[:300])
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print("FAILED", event["event_id"], str(exc)[:200])
