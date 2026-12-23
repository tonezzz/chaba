#!/usr/bin/env python3
"""timer-catalog-audit.py — fleet user-timer catalog coverage audit.

Answers "are all timers cataloged?" mechanically. For each managed
host it collects `systemctl --user list-timers` names over ssh and
classifies every timer:

  JOB      — rendered from ssot.jobs.yml (id matches a job for that host)
  FILE     — unit file codified under ansible/files/<host>/
  VENDOR   — OS/vendor shipped timers (snap, ubuntu-insights, podman,
             launchpadlib, hex transient healthchecks, etc.)
  SCRIPT   — known script-installed infra (kanban-commit, chaba-repo-sync,
             runner-agent*, device-telemetry, stacks install.sh, ...)
             — installer exists but no ansible playbook owns the unit
  ANSIBLE  — owned by an ansible playbook outside ssot.jobs.yml
             (batch-1 exclusions: jevos-swap-reclaim, mddb-embed-probe)
  MASKED   — unit state=masked on the host (deliberately dead)
  UNKNOWN  — none of the above: genuine catalog gap -> reported

UNKNOWN timers are the drift tail. A board-api /inbox note fires only
when the UNKNOWN set changes (signature dedupe, state in
~/var/chaba/timer-catalog-audit.json).

Exec-target probe (2026-12-06): for every ssot.jobs.yml job on a host,
the first resolvable path token in `exec:` (%h/, /usr/...) is checked
for existence over the same ssh channel. Catches "unit renders fine but
the script moved/was deleted" — the failure mode catalog coverage can't
see. Reported as MISSING-EXEC alongside UNKNOWN; same signature dedupe.

Usage: timer-catalog-audit.py [--hosts h1,h2] [--dry-run] [--emit]
Runs from a chaba checkout (needs docs/ssot/infrastructure/ssot.jobs.yml
+ ansible/files/). Default hosts: the 5 core linux job hosts + mn01.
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
JOBS_YML = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
FILES_DIR = REPO / "ansible/files"
STATE = Path.home() / "var/chaba/timer-catalog-audit.json"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")

DEFAULT_HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]

VENDOR_RE = re.compile(
    r"^(launchpadlib|snap\.|snapd|ubuntu-insights|ubuntu\.com|"
    r"podman|flatpak|xdg-|app-|-@|[0-9a-f]{32,}|"
    r"motd-news|man-db|sysstat|fstrim|logrotate|dpkg|e2scrub|"
    r"fwupd|packagekit|plocate|update-notifier|apport)")

# Timer names installed by repo scripts (not ansible playbooks). Extend
# as installers are found; the goal is UNKNOWN == true drift only.
SCRIPT_INSTALLED = {
    "kanban-commit.timer", "chaba-repo-sync.timer",
    "chaba-served-mirror-sync.timer", "device-telemetry.timer",
    "device-telemetry-prune.timer", "runner-agent.timer",
    "runner-agent-converge.timer", "runner-tools-converge.timer",
    "openchamber-update.timer", "opencode-upgrade.timer",
    "ada-ocb-smoke.timer", "ada-ocb-eval.timer",
    "ada-ocb-bridge-sync.timer",
    # stacks/services/ada-scenario-runner/install.sh — the smoke suite's
    # .service is podman-quadlet generated (cannot be a rendered unit),
    # and ada-bench-casting is currently masked on idc03.
    "ada-scenario-smoke.timer", "ada-bench-casting.timer",
}

# Timers owned by ansible playbooks (not ssot.jobs.yml renders, not
# ansible/files codification). batch-1 exclusions, confirmed 2026-12-05:
#   jevos-swap-reclaim  — ansible/playbooks/archive/idc03-swap-placement.yml
#   mddb-embed-probe    — ansible-managed (Requires/RandomizedDelaySec/
#                         AccuracySec/Restart=on-failure — render-jobs
#                         cannot express them)
ANSIBLE_MANAGED = {
    "jevos-swap-reclaim.timer", "mddb-embed-probe.timer",
}

HOST_ALIASES = {"tony_dell": "tony-dell", "tony_omen": "tony-omen"}


def job_timers():
    """-> {host: set(timer-name)} from ssot.jobs.yml (id + .timer)."""
    import yaml
    doc = yaml.safe_load(JOBS_YML.read_text())
    jobs = doc.get("jobs", doc if isinstance(doc, list) else [])
    out = {}
    for j in jobs:
        host = HOST_ALIASES.get(str(j.get("host", "")), j.get("host"))
        jid = j.get("id")
        if host and jid:
            out.setdefault(host, set()).add(f"{jid}.timer")
    return out


def file_timers():
    """-> {host: set(timer-name)} from ansible/files/<host>/**."""
    out = {}
    for d in FILES_DIR.iterdir():
        if not d.is_dir():
            continue
        host = d.name
        names = {p.name for p in d.rglob("*.timer")}
        if names:
            out[host] = names
    return out


def host_timers(host: str):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
           "systemctl --user list-timers --all --no-legend 2>/dev/null "
           "| grep -o '[^ ]*\\.timer' | sort -u"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return {l.strip() for l in r.stdout.splitlines() if l.strip()}
    except Exception as e:
        return {f"__SSH_ERROR__ {e}"}


def masked_timers(host: str):
    """Timer units in state=masked on the host — deliberately dead, can
    never elapse (e.g. idc02 wp-backup-pull)."""
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
           "systemctl --user list-unit-files --type=timer "
           "--state=masked --no-legend 2>/dev/null | awk '{print $1}'"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return {l.strip() for l in r.stdout.splitlines() if l.strip()}
    except Exception:
        return set()


PATH_RE = re.compile(r"(?:%h|/)[^\s'\";|&]+")

# launchers/interpreters/container tooling — never the real exec target;
# skipping them lands on the script/volume path that actually matters
LAUNCHER_BASENAMES = {
    "python", "python3", "bash", "sh", "zsh", "dash", "env", "timeout",
    "nice", "ionice", "nohup", "setsid", "chrt", "taskset", "stdbuf",
    "xargs", "parallel", "podman", "docker", "nerdctl", "systemctl",
    "systemd-run", "sudo", "doas", "watch", "flock", "unshare", "bwrap",
}


def _is_launcher(path: str) -> bool:
    return path.rsplit("/", 1)[-1] in LAUNCHER_BASENAMES


def job_exec_targets():
    """-> {host: {job_id: first-real-path-token}} from ssot.jobs.yml execs.

    Walks exec tokens left to right; the first path token that is NOT a
    launcher/interpreter (python3, bash, podman, systemctl...) is the
    target — the script, playbook dir, or podman volume src. Later
    tokens are flags/output paths that legitimately may not exist.
    """
    import yaml
    doc = yaml.safe_load(JOBS_YML.read_text())
    jobs = doc.get("jobs", doc if isinstance(doc, list) else [])
    out = {}
    for j in jobs:
        host = HOST_ALIASES.get(str(j.get("host", "")), j.get("host"))
        jid, ex = j.get("id"), str(j.get("exec", ""))
        if not (host and jid and ex):
            continue
        for tok in ex.split():
            if "=" in tok and not tok.startswith(("/", "%")):
                continue  # VAR=value env assignment
            m = PATH_RE.search(tok)
            if not m:
                continue
            p = m.group(0).rstrip("',")
            if "://" in p or _is_launcher(p):
                continue
            # podman -v src:dst:opts -> keep host-side src
            if ":" in p and not p.startswith("%h"):
                head = p.split(":", 1)[0]
                if head.startswith("/"):
                    p = head
            out.setdefault(host, {})[jid] = p
            break
    return out


def host_missing_execs(host: str, targets: dict):
    """-> {job_id: path} for targets that do not exist on host.
    One ssh round-trip; %h expands to the remote user's $HOME."""
    if not targets:
        return {}
    lines = "".join(f"{jid}\t{p}\n" for jid, p in sorted(targets.items()))
    script = (
        "while IFS=$'\\t' read -r jid p; do\n"
        "  pp=\"${p//%h/$HOME}\"\n"
        "  [ -e \"$pp\" ] || printf 'MISSING\\t%s\\t%s\\n' \"$jid\" \"$p\"\n"
        "done\n")
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
             "bash", "-s"],
            input=lines, capture_output=True, text=True,
            timeout=60)
    except Exception as e:
        return {"__SSH_ERROR__": str(e)}
    out = {}
    for l in r.stdout.splitlines():
        parts = l.split("\t")
        if len(parts) == 3 and parts[0] == "MISSING":
            out[parts[1]] = parts[2]
    return out


def classify(host, timers, jobs, files, masked=frozenset()):
    res = {"JOB": [], "FILE": [], "VENDOR": [], "SCRIPT": [],
           "ANSIBLE": [], "MASKED": [], "UNKNOWN": []}
    jset = jobs.get(host, set())
    fset = files.get(host, set())
    for t in sorted(timers):
        if t in jset:
            res["JOB"].append(t)
        elif t in fset:
            res["FILE"].append(t)
        elif VENDOR_RE.match(t):
            res["VENDOR"].append(t)
        elif t in SCRIPT_INSTALLED:
            res["SCRIPT"].append(t)
        elif t in ANSIBLE_MANAGED:
            res["ANSIBLE"].append(t)
        elif t in masked:
            res["MASKED"].append(t)
        else:
            res["UNKNOWN"].append(t)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hosts", default=",".join(DEFAULT_HOSTS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--emit", action="store_true",
                    help="post /inbox note when UNKNOWN set changes")
    args = ap.parse_args()

    jobs, files = job_timers(), file_timers()
    exec_targets = job_exec_targets()
    report, missing_exec = {}, {}
    for host in [h.strip() for h in args.hosts.split(",") if h.strip()]:
        timers = host_timers(host)
        if any(t.startswith("__SSH_ERROR__") for t in timers):
            report[host] = {"ERROR": sorted(timers)}
            continue
        report[host] = classify(host, timers, jobs, files,
                                masked_timers(host))
        me = host_missing_execs(host, exec_targets.get(host, {}))
        if me:
            missing_exec[host] = me

    unknown = {h: v["UNKNOWN"] for h, v in report.items()
               if isinstance(v, dict) and v.get("UNKNOWN")}
    errors = {h: v["ERROR"] for h, v in report.items()
              if isinstance(v, dict) and v.get("ERROR")}

    print(f"timer-catalog-audit {dt_now()}")
    for h, v in report.items():
        if "ERROR" in v:
            print(f"  {h}: SSH ERROR {v['ERROR']}")
            continue
        print(f"  {h}: job={len(v['JOB'])} file={len(v['FILE'])} "
              f"vendor={len(v['VENDOR'])} script={len(v['SCRIPT'])} "
              f"ansible={len(v['ANSIBLE'])} masked={len(v['MASKED'])} "
              f"UNKNOWN={len(v['UNKNOWN'])}")
        for t in v["UNKNOWN"]:
            print(f"      ? {t}")
    for h, me in sorted(missing_exec.items()):
        print(f"  {h}: MISSING-EXEC={len(me)}")
        for jid, p in sorted(me.items()):
            print(f"      ! {jid} -> {p}")
    if errors:
        print(f"unreachable: {', '.join(errors)}", file=sys.stderr)

    if args.dry_run or not args.emit:
        return 0

    sig = hashlib.sha256(json.dumps(
        {"unknown": {h: sorted(v) for h, v in unknown.items()},
         "missing_exec": {h: sorted(v.items()) for h, v in missing_exec.items()}},
        sort_keys=True).encode()).hexdigest()[:16]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    last = {}
    if STATE.exists():
        try:
            last = json.loads(STATE.read_text())
        except Exception:
            last = {}
    if last.get("sig") == sig:
        print(f"signature {sig} unchanged — no note")
        return 0
    if not unknown and not missing_exec:
        print("no UNKNOWN timers, no missing exec targets — catalog clean")
        STATE.write_text(json.dumps({"sig": sig}))
        return 0
    lines = []
    if unknown:
        lines += ["timer-catalog-audit: uncataloged user timers "
                  "(not ssot.jobs.yml, not ansible/files, not vendor, "
                  "not known script-installed):", ""]
        for h, ts in sorted(unknown.items()):
            lines.append(f"{h} ({len(ts)}):")
            lines += [f"  - {t}" for t in ts]
    if missing_exec:
        if lines:
            lines.append("")
        lines += ["timer-catalog-audit: job exec targets missing on host "
                  "(unit renders, script/path gone):", ""]
        for h, me in sorted(missing_exec.items()):
            lines.append(f"{h} ({len(me)}):")
            lines += [f"  - {jid} -> {p}" for jid, p in sorted(me.items())]
    body = {"text": "\n".join(lines)[:3500],
            "label": "timer-catalog-audit",
            "priority": "low",
            "tags": ["ops", "ansible", "drift"],
            "owner": "tony"}
    req = urllib.request.Request(
        BOARD_API + "/inbox", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(f"inbox note posted: HTTP {r.status} sig={sig}")
    except Exception as e:
        print(f"inbox post failed: {e}", file=sys.stderr)
        return 1
    STATE.write_text(json.dumps({"sig": sig}))
    return 0


def dt_now():
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


if __name__ == "__main__":
    sys.exit(main())
