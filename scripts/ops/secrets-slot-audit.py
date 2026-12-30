#!/usr/bin/env python3
"""secrets-slot-audit — fleet ~/.config/secrets census vs ansible slot declarations.

Sibling of timer-catalog-audit / quadlet-catalog-audit. For every job host:

  declared slots  — ansible/inventory/host_vars/<host>/vars.yml secrets_slots[].name
                    (relative paths inside secrets_dir = ~/.config/secrets;
                    no secrets_dir overrides exist fleet-wide). Slots with a
                    `dest:` key live in tool dirs outside secrets_dir and are
                    probed separately (DEST-MISSING / DEST-MODE).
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


def declared_slots(host: str):
    """-> ({dir slot names}, {name: dest}) for a host_vars dir.

    Slots carrying `dest:` live outside ~/.config/secrets (tool dirs —
    the secrets role's GAP2 extension); they are audited separately via
    `dest_files`, never against the secrets-dir census.
    """
    p = HOST_VARS / host / "vars.yml"
    if not p.exists():
        return set(), {}
    import yaml
    doc = yaml.safe_load(p.read_text()) or {}
    slots = doc.get("secrets_slots") or []
    names, dests = set(), {}
    for s in slots:
        if isinstance(s, dict):
            n = s.get("name")
            d = s.get("dest")
        else:
            n, d = s, None
        if n:
            n = str(n).lstrip("./")
            if d:
                dests[n] = str(d)
            else:
                names.add(n)
    return names, dests


def live_files(host: str):
    """-> {relpath: mode-octal-str}, {} if secrets dir absent, None if probe failed.

    The __DONE__ canary distinguishes a failed ssh/probe (-> None ->
    host reported UNREACHABLE) from a legitimately absent/empty secrets
    dir (-> {}). Without it an ssh failure read as files=0 and every
    declared slot as MISSING — the 2026-12-30 idc03/tony-omen false
    positive (OPS-3731).
    """
    cmd = ("if [ -d \"$HOME/.config/secrets\" ]; then "
           "cd \"$HOME/.config/secrets\" && "
           "find . -type f -printf '%m %P\\n' | sort; "
           "else echo __NODIR__; fi; echo __DONE__")
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, cmd],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0 or "__DONE__" not in r.stdout:
        return None
    if "__NODIR__" in r.stdout:
        return {}
    out = {}
    for line in r.stdout.splitlines():
        if line.startswith("__"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[1]] = parts[0]
    return out


def dest_files(host: str, dests: dict):
    """-> {slot name: mode-octal|'MISSING'} for slots with `dest:` overrides.

    One ssh call stats every declared dest path (names+modes only, never
    contents). None = unreachable/probe failed.
    """
    if not dests:
        return {}
    import shlex
    paths = " ".join(shlex.quote(d) for d in dests.values())
    cmd = ("for f in " + paths + "; do "
           "if [ -f \"$f\" ]; then stat -c '%a' \"$f\"; else echo MISSING; fi; "
           "done; echo __DONE__")
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, cmd],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0 or "__DONE__" not in r.stdout:
        return None
    modes = [w for w in r.stdout.split() if w != "__DONE__"]
    out = {}
    for (name, _), mode in zip(dests.items(), modes):
        out[name] = mode
    return out


def classify(host: str):
    slots, dests = declared_slots(host)
    files = live_files(host)
    res = {"slots": len(slots), "files": 0 if files is None else len(files),
           "dest_slots": len(dests)}
    if files is None:
        res["unreachable"] = True
        return res
    res["missing"] = sorted(slots - set(files))
    if dests:
        df = dest_files(host, dests)
        if df is None:
            res["dest-audit-error"] = True
        else:
            res["dest-missing"] = sorted(
                n for n, m in df.items() if m == "MISSING")
            res["dest-mode-drift"] = sorted(
                f"{n} -> {dests[n]} ({m})"
                for n, m in df.items() if m not in ("MISSING", "600"))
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
        dmiss = c.get("dest-missing", [])
        dmd = c.get("dest-mode-drift", [])
        flag = miss or md or dmiss or dmd
        actionable |= bool(flag)
        lines.append(
            f"{h}: slots={c['slots']} files={c['files']} "
            f"dest-slots={c.get('dest_slots', 0)} "
            f"missing={len(miss)} mode-drift={len(md)} "
            f"undeclared={len(und)} archived={len(c.get('archived', []))}")
        details = []
        for m in miss:
            details.append(f"  MISSING {m}")
        for m in dmiss:
            details.append(f"  DEST-MISSING {m}")
        for m in dmd:
            details.append(f"  DEST-MODE {m}")
        for m in md:
            details.append(f"  MODE {m}")
        for m in umd:
            details.append(f"  UNDECLARED+MODE {m}")
        # cap per-host detail — a host with dozens of missing slots used
        # to dump the whole list into focus.text and trip the
        # ssot-prose-smell CI check (2026-12-30 validate failure)
        shown = details[:12]
        lines.extend(shown)
        if len(details) > len(shown):
            lines.append(f"  ... +{len(details) - len(shown)} more "
                         "(full list in job report/state)")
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
              f"dest-slots={c.get('dest_slots', 0)} "
              f"missing={len(c['missing'])} mode-drift={len(c['mode-drift'])} "
              f"undeclared={len(c['undeclared'])} archived={len(c.get('archived', []))}")
        for m in c.get("dest-missing", []):
            print(f"    DEST-MISSING {m}")
        for m in c.get("dest-mode-drift", []):
            print(f"    DEST-MODE {m}")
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
