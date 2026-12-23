#!/usr/bin/env python3
"""socket-census-audit — fleet TCP listener census (user-owned processes).

Roadmap surface #1 of the fleet-census family (sibling of
timer/quadlet/secrets audits). Per host, `ss -tlnHp` is parsed for
listeners owned by the tony user (system daemons out of scope) and
classified by bind exposure:

  LOOPBACK   — 127.0.0.0/8, ::1           (fine)
  TAILNET    — 100.64.0.0/10              (fine — tailnet only)
  WILDCARD   — 0.0.0.0, [::]              (LAN-exposed — the risk class)
  OTHER      — anything else (LAN IP, unexpected)

First pass is census + wildcard surfacing: ssot.services.yml port
declarations are too free-form for reliable matching yet, so the
listener set itself is the report. A board-api /inbox note fires only
when the listener signature changes (state in
~/var/chaba/socket-census-audit.json).

Usage: socket-census-audit.py [--hosts h1,h2] [--dry-run] [--json]
Runs on idc03 from a chaba checkout.
"""

import argparse
import hashlib
import ipaddress
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE = Path.home() / "var/chaba/socket-census-audit.json"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DEFAULT_HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]


def bind_class(addr: str) -> str:
    a = addr.strip("[]")
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        return "OTHER"
    if ip.is_loopback:
        return "LOOPBACK"
    if ip in ipaddress.ip_network("100.64.0.0/10"):
        return "TAILNET"
    if ip.is_unspecified:
        return "WILDCARD"
    return "OTHER"


def host_listeners(host: str):
    """-> {proto-addr-port: {class, proc}} for tony-owned listeners."""
    cmd = ("ss -tlnHp 2>/dev/null | awk 'NR>1 {print}' | "
           "grep -E 'users:\\(\\(\"[^\"]+\"' | head -200")
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, cmd],
            capture_output=True, text=True, timeout=30)
    except Exception as e:
        return {"__SSH_ERROR__": str(e)}
    out = {}
    for line in r.stdout.splitlines():
        # LISTEN 0 4096 127.0.0.1:11434 0.0.0.0:* users:(("ollama",pid=123,fd=4))
        parts = line.split()
        if len(parts) < 5 or parts[0] != "LISTEN":
            continue
        local = parts[3]
        addr, _, port = local.rpartition(":")
        addr = addr.strip("[]")
        proc = ""
        if "users:" in line:
            proc = line.split("users:((", 1)[1].split('"', 1)[0]
        key = f"{addr}:{port}"
        out[key] = {"class": bind_class(addr or "0.0.0.0"), "proc": proc}
    return out


def signature(report: dict) -> str:
    slim = {h: sorted(v.keys()) for h, v in report.items()
            if not h.startswith("_") and isinstance(v, dict)}
    return hashlib.sha256(json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


def post_inbox(report: dict):
    lines = [f"socket-census-audit {report.get('_ts', '')}"]
    for h, listeners in sorted(report.items()):
        if h.startswith("_") or not isinstance(listeners, dict):
            continue
        if "__SSH_ERROR__" in listeners:
            lines.append(f"{h}: UNREACHABLE")
            continue
        wild = {k: v["proc"] for k, v in listeners.items()
                if v["class"] == "WILDCARD"}
        other = {k: v["proc"] for k, v in listeners.items()
                 if v["class"] == "OTHER"}
        counts = {}
        for v in listeners.values():
            counts[v["class"]] = counts.get(v["class"], 0) + 1
        lines.append(
            f"{h}: {len(listeners)} listeners "
            f"(loopback={counts.get('LOOPBACK', 0)} "
            f"tailnet={counts.get('TAILNET', 0)} "
            f"wildcard={counts.get('WILDCARD', 0)} "
            f"other={counts.get('OTHER', 0)})")
        for k, p in sorted(wild.items()):
            lines.append(f"  WILDCARD {k} <- {p}")
        for k, p in sorted(other.items()):
            lines.append(f"  OTHER {k} <- {p}")
    body = {"text": "\n".join(lines)[:3500],
            "label": "socket-census-audit", "priority": "low",
            "tags": ["ops", "security", "drift"], "owner": "tony"}
    req = urllib.request.Request(
        BOARD_API + "/inbox", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(f"inbox note posted: HTTP {r.status}")
    except Exception as e:
        print(f"inbox post failed: {e}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hosts", help="comma list (default: core 6)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    hosts = (args.hosts.split(",") if args.hosts else DEFAULT_HOSTS)

    report = {}
    for h in hosts:
        report[h] = host_listeners(h)
    report["_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True))
        return

    print(f"socket-census-audit {report['_ts']}")
    for h, listeners in report.items():
        if h.startswith("_"):
            continue
        if "__SSH_ERROR__" in listeners:
            print(f"  {h}: UNREACHABLE {listeners['__SSH_ERROR__']}")
            continue
        counts = {}
        for v in listeners.values():
            counts[v["class"]] = counts.get(v["class"], 0) + 1
        print(f"  {h}: {len(listeners)} listeners "
              f"(lo={counts.get('LOOPBACK', 0)} "
              f"ts={counts.get('TAILNET', 0)} "
              f"wild={counts.get('WILDCARD', 0)} "
              f"other={counts.get('OTHER', 0)})")
        for k, v in sorted(listeners.items()):
            if v["class"] in ("WILDCARD", "OTHER"):
                print(f"      {v['class']:8s} {k:24s} {v['proc']}")

    if args.dry_run:
        return
    sig = signature(report)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    prev = {}
    if STATE.exists():
        try:
            prev = json.loads(STATE.read_text())
        except Exception:
            prev = {}
    report["_sig"] = sig
    if prev.get("sig") != sig:
        post_inbox(report)
    STATE.write_text(json.dumps({"sig": sig, "report": report}, indent=1))


if __name__ == "__main__":
    main()
