#!/usr/bin/env python3
"""secrets-slot-audit — fleet ~/.config/secrets census vs ansible slot declarations.

Sibling of timer-catalog-audit / quadlet-catalog-audit. For every job host:

  declared slots  — ansible/inventory/host_vars/<host>/vars.yml secrets_slots[].name
                    (relative paths inside secrets_dir = ~/.config/secrets;
                    no secrets_dir overrides exist fleet-wide)
  live files      — `find ~/.config/secrets -type f` over ssh (names+modes only,
                    NEVER contents — secrets policy)

Classes per host:
  MISSING        — slot declared, file absent (consumers will hard-fail;
                   secrets-converge --check would flag it but nothing runs
                   that on a schedule — converge-check excludes secrets diffs)
  MODE-DRIFT     — file present but mode != 0600 (resting-locations policy)
  UNDECLARED     — file present, no secrets_slots entry (not converge-managed;
                   still covered by secrets-backup's whole-dir tar — informational)

A board-api /inbox note fires only when the classified set changes
(signature dedupe, state in ~/var/chaba/secrets-slot-audit.json).

Usage: secrets-slot-audit.py [--hosts h1,h2] [--dry-run] [--json]
Runs from a chaba checkout on idc03 (needs ansible/inventory/host_vars/).
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOST_VARS = REPO / "ansible/inventory/host_vars"
STATE = Path.home() / "var/chaba/secrets-slot-audit.json"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")

DEFAULT_HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]
# hosts with host_vars but outside the job-host audit set
EXTRA_HOST_VARS = ["tony-macbook"]


def declared_slots(host: str) -> set:
    """-> set of slot names (relative paths) declared for host."""
    p = HOST_VARS / host / "vars.yml"
    if not p.exists():
        return set()
    import yaml
    doc = yaml.safe_load(p.read_text()) or {}
    slots = doc.get("secrets_slots") or []
    out = set()
    for s in slots:
        if isinstance(s, dict):
            n = s.get("name")
        else:
            n = s
        if n:
            out.add(str(n).lstrip("./"))
    return out


def live_files(host: str):
    """-> {relpath: mode-octal-str} or None if secrets dir absent/unreachable."""
    cmd = ("cd ~/.config/secrets 2>/dev/null && "
           "find . -type f -printf '%m %P\\n' | sort")
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, cmd],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        # dir may legitimately not exist -> empty; distinguish via stderr?
        # find prints nothing either way; treat empty as {} (no files)
        return {}
    out = {}
    for line in r.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[1]] = parts[0]
    return out


def classify(host: str):
    slots = declared_slots(host)
    files = live_files(host)
    res = {"slots": len(slots), "files": 0 if files is None else len(files)}
    if files is None:
        res["unreachable"] = True
        return res
    res["missing"] = sorted(slots - set(files))
    undecl = set(files) - slots
    res["undeclared"] = sorted(p for p in undecl if not is_archive_path(p))
    res["archived"] = sorted(p for p in undecl if is_archive_path(p))
    res["mode-drift"] = sorted(
        f"{p} ({m})" for p, m in files.items()
        if p in slots and m != "600")
    # undeclared LIVE files with loose perms are worth flagging;
    # archived cold-storage perms are informational only
    res["undeclared-mode-drift"] = sorted(
        f"{p} ({m})" for p, m in files.items()
        if p not in slots and m != "600" and not is_archive_path(p))
    res["archived-mode-drift"] = len(
        [p for p in undecl if is_archive_path(p)
         and files[p] != "600"])
    return res


ARCHIVE_RE = re.compile(
    r"(^|[-_.])(attic|archive|archived|from-[a-z0-9-]+|bak|old)([-_.]|$)",
    re.IGNORECASE)


def is_archive_path(rel: str) -> bool:
    """first path segment looks like cold storage, not a live slot dir."""
    return bool(ARCHIVE_RE.search(rel.split("/", 1)[0]))


def signature(report: dict) -> str:
    slim = {h: {k: v for k, v in c.items() if k not in ("slots", "files")}
            for h, c in report.items() if not h.startswith("_")}
    return hashlib.sha256(json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


def post_inbox(report: dict):
    lines = [f"secrets-slot-audit {report.get('_ts', '')}"]
    actionable = False
    for h, c in sorted(report.items()):
        if h.startswith("_"):
            continue
        if c.get("unreachable"):
            lines.append(f"{h}: UNREACHABLE")
            continue
        miss, md = c.get("missing", []), c.get("mode-drift", [])
        und, umd = c.get("undeclared", []), c.get("undeclared-mode-drift", [])
        flag = miss or md
        actionable |= bool(flag)
        lines.append(
            f"{h}: slots={c['slots']} files={c['files']} "
            f"missing={len(miss)} mode-drift={len(md)} "
            f"undeclared={len(und)} archived={len(c.get('archived', []))}")
        for m in miss:
            lines.append(f"  MISSING {m}")
        for m in md:
            lines.append(f"  MODE {m}")
        for m in umd:
            lines.append(f"  UNDECLARED+MODE {m}")
        if und and not umd:
            lines.append(f"  undeclared(0600-ok): {', '.join(und[:8])}"
                         + (" ..." if len(und) > 8 else ""))
    if not actionable:
        lines.append("no missing/mode-drift — undeclared files are "
                     "informational (still covered by secrets-backup)")
    body = {"text": "\n".join(lines)[:3500],
            "label": "secrets-slot-audit", "priority": "low",
            "tags": ["ops", "secrets", "drift"], "owner": "tony"}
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
        report[h] = classify(h)
    report["_ts"] = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc).isoformat(timespec="seconds")

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return

    print(f"secrets-slot-audit {report['_ts']}")
    for h, c in report.items():
        if h.startswith("_"):
            continue
        if c.get("unreachable"):
            print(f"  {h}: UNREACHABLE")
            continue
        print(f"  {h}: slots={c['slots']} files={c['files']} "
              f"missing={len(c['missing'])} mode-drift={len(c['mode-drift'])} "
              f"undeclared={len(c['undeclared'])} archived={len(c.get('archived', []))}")
        for m in c["missing"]:
            print(f"    MISSING {m}")
        for m in c["mode-drift"]:
            print(f"    MODE {m}")
        for m in c["undeclared-mode-drift"]:
            print(f"    UNDECLARED+MODE {m}")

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
