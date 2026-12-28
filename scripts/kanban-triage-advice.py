#!/usr/bin/env python3
"""Read-only advisory triage for a queued kanban card (local YAML only).

Uses the same deterministic L0 taxonomy as bench-kanban-triage.py.
Never writes board state. Output: JSON to stdout.

Usage:
  python3 scripts/kanban-triage-advice.py OPS-3253
  python3 scripts/kanban-triage-advice.py --all-queued --limit 30
"""
from __future__ import annotations
import argparse, glob, json, re, sys
from pathlib import Path
try:
    import yaml
    _Y = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except Exception:
    print('{"ok":false,"error":"pyyaml missing"}'); sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "docs/ssot/kanban/cards"
RULES = [
    ("runner_drift", re.compile(r"runner-agent drifted", re.I)),
    ("retry_cap", re.compile(r"retry cap:", re.I)),
    ("retry_backoff", re.compile(r"retry backoff", re.I)),
    ("unstaged_envelope", re.compile(r"lane_envelope is not staged", re.I)),
    ("launchd_mismatch", re.compile(r"executor=devin declared but this runner is launchd", re.I)),
    ("ansible_gate", re.compile(r"ansible-first gate", re.I)),
    ("push_guard", re.compile(r"push guard:", re.I)),
    ("provider_cooldown", re.compile(r"provider rate-limited", re.I)),
    ("host_overload", re.compile(r"host overloaded", re.I)),
]
PRIORITY = [r[0] for r in RULES]
ACTIONS = {
    "runner_drift": "advisory: wait for sync-runner-tools/self_update to converge runner-agent; do not re-queue",
    "retry_cap": "advisory: inspect last failure; manual ↺ re-arm only after fix; do not blind re-queue",
    "retry_backoff": "advisory: wait for backoff window; inspect failure before next claim",
    "unstaged_envelope": "advisory: draft/stage lane_envelope or pin executor=devin per card spec; do not blind re-queue",
    "launchd_mismatch": "advisory: route to a Linux systemd runner or use executor=opencode/script on mac; do not blind re-queue",
    "ansible_gate": "advisory: set ansible:<playbook> or ansible:na <reason> per ansible-first gate; do not blind re-queue",
    "push_guard": "advisory: land on a host with push creds or add required push label; do not blind re-queue",
    "provider_cooldown": "advisory: wait for devin lane cooldown; other providers may flow; do not blind re-queue",
    "host_overload": "advisory: wait for host load to clear; do not blind re-queue",
    "needs_human": "advisory: needs human triage; inspect card spec/comms",
}

def classify(comms):
    # scan newest-first for the most recent specific actionable blocker
    found = []
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if rx.search(t) and name not in found:
                found.append(name)
    # prefer the most recent specific blocker (newest-first) over host_overload
    primary = "needs_human"
    for c in reversed(comms):
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if name != "host_overload" and rx.search(t):
                primary = name
                break
        if primary != "needs_human":
            break
    if primary == "needs_human":
        primary = next((c for c in PRIORITY if c in found), "needs_human")
    ev = []
    for c in reversed(comms):
        t = str(c.get("text","")) if isinstance(c, dict) else str(c)
        if primary != "needs_human" and any(n==primary and rx.search(t) for n,rx in RULES):
            ev.append(t[:180])
        if len(ev) >= 2: break
    return found or ["needs_human"], primary, ev

def load_card(ref):
    ref = ref.upper()
    for p in glob.glob(str(CARDS / "*.yml")):
        try:
            d = yaml.load(open(p, encoding="utf-8"), Loader=_Y) or {}
        except Exception:
            continue
        if str(d.get("ref","")).upper() == ref or d.get("id") == ref:
            return d, p
    return None, None

def triage_one(d):
    a = d.get("action") or {}
    comms = [c for c in (d.get("comms") or []) if isinstance(c, dict)]
    tail = comms[-15:]
    classes, primary, ev = classify(tail)
    return {"ok": True, "ref": d.get("ref"), "id": d.get("id"),
            "title": str(d.get("title",""))[:120], "column": d.get("column"),
            "action_status": a.get("status"), "executor": a.get("executor"),
            "blocker_classes": classes, "primary_actionable": primary,
            "recommended_action": ACTIONS[primary], "evidence": ev,
            "confidence": 0.9 if primary != "needs_human" else 0.4,
            "mutations_performed": []}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref", nargs="?")
    ap.add_argument("--all-queued", action="store_true")
    ap.add_argument("--limit", type=int, default=30)
    args = ap.parse_args()
    if args.all_queued:
        out = []
        for p in sorted(glob.glob(str(CARDS / "*.yml"))):
            try:
                d = yaml.load(open(p, encoding="utf-8"), Loader=_Y) or {}
            except Exception:
                continue
            a = d.get("action") or {}
            if isinstance(a, dict) and a.get("status") == "queued":
                out.append(triage_one(d))
            if len(out) >= args.limit: break
        print(json.dumps({"ok":True,"count":len(out),"items":out}, indent=2))
        return
    if not args.ref:
        ap.error("ref or --all-queued required")
    d, p = load_card(args.ref)
    if not d:
        print(json.dumps({"ok":False,"error":"card not found","ref":args.ref})); sys.exit(1)
    print(json.dumps(triage_one(d), indent=2))

if __name__ == "__main__":
    main()
