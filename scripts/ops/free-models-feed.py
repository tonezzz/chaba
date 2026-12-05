#!/usr/bin/env python3
"""free-models-feed.py — daily digest of the ClawLabsAI/free-ai-models
dataset vs our LiteLLM free-tier routes.

Fetches https://raw.githubusercontent.com/ClawLabsAI/free-ai-models/main/data/models.json
(daily-regenerated ranking of free LLM APIs with quality score,
provider data-use policy, retention, and provider-published shutdown
dates) and diffs it against the openrouter/* model ids declared in
stacks/idc03/litellm/config.yaml.

Reports (board-api /inbox, deduped by signature):
  - NEW: top-ranked tool-capable free chat models we do NOT route yet
  - EXPIRING: routed free models whose provider published a shutdown
    date within --expiry-days
  - MAY-TRAIN: share of the top-10 that providers may train on
    (context for the ada-voice privacy gate)

State: ~/var/chaba/free-models-feed.json — inbox notes only fire when
the signature changes, so a stable list stays quiet.

Usage: free-models-feed.py [--config PATH] [--dry-run]
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

MODELS_URL = ("https://raw.githubusercontent.com/ClawLabsAI/"
              "free-ai-models/main/data/models.json")
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE = Path.home() / "var/chaba/free-models-feed.json"
TOP_N = 10
EXPIRY_DAYS = 14


def fetch_models():
    req = urllib.request.Request(MODELS_URL,
                                 headers={"User-Agent": "chaba-free-models-feed"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def routed_or_ids(config_path: Path) -> set:
    """openrouter/<id> model strings declared in the LiteLLM config."""
    ids = set()
    for m in re.finditer(r"model:\s*openrouter/([^\s'\"]+)",
                         config_path.read_text()):
        ids.add(m.group(1).strip().rstrip(","))
    return ids


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config",
                    default=str(Path.home() / "CascadeProjects/chaba/"
                                "stacks/idc03/litellm/config.yaml"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    data = fetch_models()
    models = [m for m in data.get("models", [])
              if m.get("kind") == "chat" and m.get("rank")]
    models.sort(key=lambda m: m["rank"])
    routed = routed_or_ids(Path(args.config))

    top = models[:TOP_N]
    new_candidates = [m for m in top
                      if m["id"] not in routed
                      and m.get("supports_tools")]
    may_train = sum(1 for m in top if m.get("data_use") == "may-train")

    today = dt.date.today()
    expiring = []
    for m in models:
        exp = m.get("expires")
        if not exp or m["id"] not in routed:
            continue
        try:
            days = (dt.date.fromisoformat(exp[:10]) - today).days
        except ValueError:
            continue
        if 0 <= days <= EXPIRY_DAYS:
            expiring.append((m, days))

    lines = [f"free-models-feed {data.get('updated_at', '?')}: "
             f"{len(models)} ranked free chat models, "
             f"{len(routed)} openrouter ids routed, "
             f"{may_train}/{TOP_N} top may-train",
             ""]
    if new_candidates:
        lines.append(f"NEW tool-capable free models not routed ({len(new_candidates)}):")
        for m in new_candidates:
            lines.append(f"  #{m['rank']} {m['id']} score={m.get('score')} "
                         f"data_use={m.get('data_use')} basis={m.get('basis')}")
    else:
        lines.append("NEW candidates: none in top "
                     f"{TOP_N} (tool-capable, unrouted).")
    if expiring:
        lines.append(f"EXPIRING routed models (<={EXPIRY_DAYS}d):")
        for m, days in expiring:
            lines.append(f"  {m['id']} expires {m['expires'][:10]} "
                         f"({days}d)")
    sig = hashlib.sha256(json.dumps(
        {"new": [m["id"] for m in new_candidates],
         "exp": [(m["id"], m["expires"]) for m, _ in expiring],
         "may": may_train}, sort_keys=True).encode()).hexdigest()[:16]
    lines.append(f"sig={sig}")
    text = "\n".join(lines)
    print(text)

    if args.dry_run:
        return 0

    STATE.parent.mkdir(parents=True, exist_ok=True)
    last = {}
    if STATE.exists():
        try:
            last = json.loads(STATE.read_text())
        except Exception:
            last = {}
    if last.get("sig") == sig:
        print("signature unchanged — no inbox note")
        return 0

    if new_candidates or expiring:
        body = {"text": text[:3500],
                "label": "free-models-feed",
                "priority": "low",
                "tags": ["ops", "models", "free-tier"],
                "owner": "tony"}
        req = urllib.request.Request(
            BOARD_API + "/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                print(f"inbox note posted: HTTP {r.status}")
        except Exception as e:
            print(f"inbox post failed: {e}", file=sys.stderr)
            return 1
    STATE.write_text(json.dumps({"sig": sig,
                                 "at": dt.datetime.now(
                                     dt.timezone.utc).isoformat()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
