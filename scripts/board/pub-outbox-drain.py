#!/usr/bin/env python3
"""Trigger a board-api publication outbox drain (timer entry point).

board-api owns every sink (including wiki-education) and the retry state;
this script only POSTs {op:"drain"} to the local board-api and prints the
small summary. Individual delivery failures are recorded by board-api and
are NOT a timer failure. Exit 1 only when board-api cannot be reached.
"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("BOARD_API_URL", "http://127.0.0.1:8787").rstrip("/") + "/publish"
TIMEOUT = float(os.environ.get("PUB_DRAIN_CLIENT_TIMEOUT", "180"))

req = urllib.request.Request(
    URL,
    data=json.dumps({"op": "drain"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        result = json.load(resp)
except (urllib.error.URLError, OSError, ValueError) as exc:
    print("board-api drain unreachable:", exc, file=sys.stderr)
    sys.exit(1)

summary = {k: result.get(k) for k in
           ("message", "delivered", "retrying", "dead", "pending", "deferred")}
if result.get("drained"):
    summary["drained"] = result["drained"]
print("drain:", json.dumps(summary, ensure_ascii=False))
