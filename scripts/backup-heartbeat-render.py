#!/usr/bin/env python3
"""backup-heartbeat-render — render ExecStartPost/ExecStopPost drop-ins
for the declared backup producers in docs/ssot/ssot.backup-repos.yml.

card backup-freshness-heartbeat (2026-12-12). Consumed by
ansible/playbooks/backup-heartbeat-converge.yml (controller-side pipe,
same shape as systemd-governance.py): each enabled repo gets a user
drop-in

    ~/.config/systemd/user/<unit>.service.d/zz-backup-heartbeat.conf

containing:

    [Service]
    ExecStartPost=-<helper> --repo <id> --unit <unit> <age args>
    ExecStopPost=-/bin/sh -c 'if [ "$SERVICE_RESULT" != success ]; then
        exec <helper> --repo <id> --fail --unit <unit>; fi'

ExecStartPost runs only when the unit's ExecStart chain succeeded ->
the ok:true heartbeat; ExecStopPost always runs and posts ok:false
only on a non-success SERVICE_RESULT -> the watcher can distinguish
"ran and failed" from "never ran" (no heartbeat at all).

Usage:
    backup-heartbeat-render.py --host idc03        # JSON plan for one
                                                  # ssot.jobs host key
    backup-heartbeat-render.py --all               # every host
    backup-heartbeat-render.py --check             # validate manifest
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("backup-heartbeat-render: PyYAML required")

REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "docs" / "ssot" / "ssot.backup-repos.yml"
HELPER_SRC = "scripts/ops/backup-heartbeat-report.sh"
HELPER_DST = "%h/.local/bin/backup-heartbeat-report.sh"
DROPIN_NAME = "zz-backup-heartbeat.conf"
REPO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
UNIT_RE = re.compile(r"^[A-Za-z0-9_@.:-]+\.service$")


def age_args(repo: dict) -> str:
    """Producer-side snapshot-age probe args for the helper."""
    probe = str(repo.get("age_probe") or "none")
    if probe == "restic":
        return "--restic"
    if probe.startswith("glob:"):
        pat = probe[len("glob:"):]
        if not pat:
            return ""
        # single-quote for the systemd Exec word-split; patterns here
        # never contain quotes by registry convention
        return f"--glob '{pat}'"
    return ""


def dropin_content(repo: dict) -> str:
    rid = str(repo["id"])
    unit = str(repo["unit"])
    aa = age_args(repo)
    ok_line = (f"ExecStartPost=-{HELPER_DST} --repo {rid} "
               f"--unit {unit}" + (f" {aa}" if aa else ""))
    fail_line = (
        "ExecStopPost=-/bin/sh -c 'if [ \"$SERVICE_RESULT\" != success "
        f"]; then exec {HELPER_DST} --repo {rid} --fail "
        f"--unit {unit}; fi'")
    return "[Service]\n" + ok_line + "\n" + fail_line + "\n"


def load(manifest: Path = MANIFEST):
    doc = yaml.safe_load(Path(manifest).read_text()) or {}
    return doc.get("repos") or []


def validate(repos: list[dict]) -> list[str]:
    errs = []
    seen = set()
    for r in repos:
        rid = str(r.get("id") or "")
        if not REPO_ID_RE.match(rid):
            errs.append(f"bad repo id {rid!r}")
        if rid in seen:
            errs.append(f"duplicate repo id {rid}")
        seen.add(rid)
        unit = str(r.get("unit") or "")
        if not UNIT_RE.match(unit):
            errs.append(f"{rid}: unit {unit!r} must end in .service")
        if not r.get("host"):
            errs.append(f"{rid}: missing host")
        try:
            float(r.get("stale_after_h") or 26)
        except (TypeError, ValueError):
            errs.append(f"{rid}: bad stale_after_h "
                        f"{r.get('stale_after_h')!r}")
    return errs


def plan_host(repos: list[dict], host: str) -> dict:
    """Render plan for one ssot.jobs.yml host key."""
    entries = []
    for r in repos:
        if str(r.get("host")) != host or not r.get("enabled", True):
            continue
        if r.get("standby"):
            # standby/failover repos share the producer's unit — a
            # drop-in would collide on <unit>.service.d/
            # zz-backup-heartbeat.conf AND post the wrong repo id.
            # Their heartbeat is script-driven on failover runs only.
            continue
        unit = str(r["unit"])
        entries.append({
            "repo": str(r["id"]),
            "unit": unit,
            "dropin_dir": "~/.config/systemd/user/" + unit + ".d",
            "dropin_path": ("~/.config/systemd/user/" + unit + ".d/"
                            + DROPIN_NAME),
            "content": dropin_content(r),
        })
    return {"host": host, "helper_src": HELPER_SRC,
            "helper_dst": HELPER_DST, "dropins": entries}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", help="ssot.jobs.yml host key")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="validate manifest only")
    ap.add_argument("--manifest", default=str(MANIFEST))
    args = ap.parse_args()

    repos = load(Path(args.manifest))
    errs = validate(repos)
    if errs:
        for e in errs:
            print(f"ERR {e}")
        return 2
    if args.check:
        print(f"OK {len(repos)} declared backup repos")
        return 0
    if args.all:
        hosts = sorted({str(r.get("host")) for r in repos})
        print(json.dumps([plan_host(repos, h) for h in hosts]))
        return 0
    if not args.host:
        ap.error("--host <key> or --all required")
    print(json.dumps(plan_host(repos, args.host)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
