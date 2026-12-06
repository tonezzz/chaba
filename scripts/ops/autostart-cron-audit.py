#!/usr/bin/env python3
"""autostart-cron-audit — fleet autostart + user-crontab census.

Sixth census probe (sibling of timer/quadlet/secrets/socket/podman).
Last unchecked scheduler surface: things that run OUTSIDE systemd —
~/.config/autostart/*.desktop and `crontab -l` per host over ssh.

Cron entries are classified against ssot.jobs.yml execs + known
vendor schedulers:
  JOB        — exec path already cataloged in ssot.jobs.yml (cron is
               a duplicate/invisible shadow of a rendered job)
  REPO-SCRIPT— exec points into a chaba checkout but is NOT in
               ssot.jobs.yml (catalog drift — should be codified or
               declared cron-allowed)
  VENDOR     — known third-party schedulers (acme.sh etc.)
  UNKNOWN    — anything else

Autostart: .desktop names classed DESKTOP; other files classed FILE,
reclassed HELPER when a .desktop Exec= line references them (e.g.
screen-off.sh exec'd by screen-timeout.desktop — live, not inert).
Unreferenced FILEs are the drift signal.

Deduped board-api /inbox note on classified-set change only.
State: ~/var/chaba/autostart-cron-audit.json
Usage: autostart-cron-audit.py [--hosts a,b] [--dry-run] [--json]
Runs on idc03 from a chaba checkout.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE = Path.home() / "var/chaba/autostart-cron-audit.json"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DEFAULT_HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]
JOBS_YML = Path(__file__).resolve().parents[2] / "docs/ssot/infrastructure/ssot.jobs.yml"

VENDOR_CRON = ("acme.sh", "php", "certbot", "unattended-upgrades")
REMOTE = (
    "echo '--CRON--'; crontab -l 2>/dev/null | grep -v '^#' | grep -v '^$'; "
    "echo '--AUTOSTART--'; ls ~/.config/autostart/ 2>/dev/null; "
    "echo '--DESKTOPS--'; cat ~/.config/autostart/*.desktop ~/.config/autostart/*/*.desktop 2>/dev/null"
)


def job_exec_tokens():
    """Basename set of script paths referenced by ssot.jobs.yml execs."""
    toks = set()
    try:
        import yaml
        data = yaml.safe_load(JOBS_YML.read_text())
        for j in data.get("jobs", []):
            ex = j.get("exec")
            for e in (ex if isinstance(ex, list) else [ex] or []):
                for tok in re.findall(r"[/\w.\-]+\.(?:sh|py|mjs|js|ts)\b", str(e)):
                    toks.add(Path(tok).name)
    except Exception:
        pass
    return toks


def classify_cron(line: str, job_tokens: set) -> tuple[str, str]:
    """-> (class, command-summary)"""
    # strip leading schedule fields (5 time fields, or @daily etc.)
    m = re.match(r"\s*(@\w+|(?:[\w*,/\-]+\s+){4}[\w*,/\-]+)\s+(.*)", line)
    cmd = m.group(2).strip() if m else line.strip()
    cmd = cmd.strip('"').strip("'")
    base = None
    for tok in re.findall(r"[/\w.\-]+\.(?:sh|py|mjs|js|ts)\b", cmd):
        base = Path(tok).name
        break
    low = cmd.lower()
    if any(v in low for v in VENDOR_CRON):
        return "VENDOR", cmd[:120]
    if base and base in job_tokens:
        return "JOB", cmd[:120]
    if "CascadeProjects/chaba" in cmd or "/chaba/" in cmd:
        return "REPO-SCRIPT", cmd[:120]
    return "UNKNOWN", cmd[:120]


def host_census(host: str, job_tokens: set):
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
             REMOTE], capture_output=True, text=True, timeout=30)
    except Exception as e:
        return {"__SSH_ERROR__": str(e)}
    if r.returncode != 0 and not r.stdout.strip():
        return {"__SSH_ERROR__": (r.stderr or "ssh failed").strip()[:200]}
    out = {"cron": [], "autostart": [], "_desktops": ""}
    section = None
    for line in r.stdout.splitlines():
        line = line.strip()
        if line == "--CRON--":
            section = "cron"
            continue
        if line == "--AUTOSTART--":
            section = "autostart"
            continue
        if line == "--DESKTOPS--":
            section = "desktops"
            continue
        if not line:
            continue
        if section == "cron":
            cls, cmd = classify_cron(line, job_tokens)
            out["cron"].append({"class": cls, "line": line[:160], "cmd": cmd})
        elif section == "autostart":
            out["autostart"].append({
                "name": line,
                "class": "DESKTOP" if line.endswith(".desktop") else "FILE"})
        elif section == "desktops":
            out["_desktops"] += line + "\n"
    for x in out["autostart"]:
        if x["class"] == "FILE" and x["name"] in out["_desktops"]:
            x["class"] = "HELPER"
    out.pop("_desktops", None)
    return out


def signature(report: dict) -> str:
    slim = {}
    for h, c in report.items():
        if h.startswith("_") or not isinstance(c, dict) or "__SSH_ERROR__" in c:
            continue
        slim[h] = {
            "cron": [(x["class"], x["cmd"]) for x in c["cron"]],
            "autostart": [(x["name"], x["class"]) for x in c["autostart"]],
        }
    return hashlib.sha256(json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


def post_inbox(report: dict):
    lines = [f"autostart-cron-audit {report.get('_ts', '')}"]
    for h, c in sorted(report.items()):
        if h.startswith("_"):
            continue
        if "__SSH_ERROR__" in c:
            lines.append(f"{h}: UNREACHABLE")
            continue
        flagged = [x for x in c["cron"] if x["class"] in ("JOB", "REPO-SCRIPT", "UNKNOWN")]
        unref = [x["name"] for x in c["autostart"] if x["class"] == "FILE"]
        lines.append(
            f"{h}: cron={len(c['cron'])} autostart={len(c['autostart'])}"
            + (f" FLAGGED={len(flagged)}" if flagged else "")
            + (f" FILE={len(unref)}" if unref else ""))
        for x in flagged:
            lines.append(f"  {x['class']} {x['line'][:140]}")
        for n in unref:
            lines.append(f"  FILE {n}")
    body = {"text": "\n".join(lines)[:3500],
            "label": "autostart-cron-audit", "priority": "low",
            "tags": ["ops", "cron", "drift"], "owner": "tony"}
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
    ap.add_argument("--hosts", help="comma list")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    hosts = args.hosts.split(",") if args.hosts else DEFAULT_HOSTS
    job_tokens = job_exec_tokens()

    report = {h: host_census(h, job_tokens) for h in hosts}
    report["_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True))
        return
    print(f"autostart-cron-audit {report['_ts']}")
    for h, c in report.items():
        if h.startswith("_"):
            continue
        if "__SSH_ERROR__" in c:
            print(f"  {h}: UNREACHABLE")
            continue
        flagged = [x for x in c["cron"] if x["class"] in ("JOB", "REPO-SCRIPT", "UNKNOWN")]
        unref = [x["name"] for x in c["autostart"] if x["class"] == "FILE"]
        print(f"  {h}: cron={len(c['cron'])} autostart={len(c['autostart'])}")
        for x in flagged:
            print(f"      {x['class']:11} {x['line'][:130]}")
        for n in unref:
            print(f"      FILE        {n}")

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
    if prev.get("sig") != sig:
        post_inbox(report)
    STATE.write_text(json.dumps({"sig": sig, "report": report}, indent=1))


if __name__ == "__main__":
    main()
