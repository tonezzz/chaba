#!/usr/bin/env python3
"""podman-census-audit — fleet container census vs quadlet declarations.

Roadmap surface (sibling of timer/quadlet/secrets/socket audits).
Per host: `podman ps -a` + `~/.config/containers/systemd/*.container`
names over ssh. Classes:

  RUNNING    — Up *
  DEAD       — Exited/Created/Dead/Configured (hygiene: quadlet-only
               policy wants declared-or-dead; dead containers accumulate
               disk + hide failures)
  RESTARTING — Restarting/unstable
  UNMANAGED  — running container with NO matching .container quadlet
               (hand `podman run` drift — bypasses the quadlet catalog)

Managed-name resolution: quadlet basename AND its ContainerName=
override (plus systemd- prefixed variants) — e.g. chaba-postgres.container
declares ContainerName=chaba-postgres-16; basename-only matching
false-positives on renamed containers. A board-api /inbox note
fires only when the classified set changes (dedupe state in
~/var/chaba/podman-census-audit.json).

Usage: podman-census-audit.py [--hosts h1,h2] [--dry-run] [--json]
Runs on idc03 from a chaba checkout.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE = Path.home() / "var/chaba/podman-census-audit.json"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DEFAULT_HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]

# Running containers intentionally NOT quadlet-managed (OPS-1935 triage
# 2026-12-06): vcast worker pools are spawned/destroyed by the vcast
# system; mddb-lab is a lab-tier instance by convention. fnmatch globs.
UNMANAGED_ALLOWLIST = {
    "idc02": ["vcast-*", "mddb-lab"],
    "idc03": ["vcast-*"],
}

REMOTE = (
    "podman ps -a --format '{{.Names}}|{{.Status}}|{{.Image}}|{{.CreatedAt}}' 2>/dev/null; "
    "echo '---QUADLETS---'; "
    "for f in ~/.config/containers/systemd/*.container; do "
    "b=$(basename \"$f\" .container); "
    "cn=$(grep -m1 '^ContainerName=' \"$f\" 2>/dev/null | cut -d= -f2- | tr -d '[:space:]'); "
    "echo \"$b|$cn\"; done | sort"
)


def host_census(host: str):
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
             REMOTE],
            capture_output=True, text=True, timeout=40)
    except Exception as e:
        return {"__SSH_ERROR__": str(e)}
    if r.returncode != 0 and not r.stdout.strip():
        return {"__SSH_ERROR__": (r.stderr or "ssh failed").strip()[:200]}
    out = {"containers": {}, "quadlets": []}
    section = "containers"
    for line in r.stdout.splitlines():
        line = line.strip()
        if line == "---QUADLETS---":
            section = "quadlets"
            continue
        if not line:
            continue
        if section == "quadlets":
            b, _, cn = line.partition("|")
            out["quadlets"].append(b if not cn else f"{b}|{cn}")
        else:
            name, _, rest = line.partition("|")
            status, _, rest2 = rest.partition("|")
            image, _, created = rest2.partition("|")
            s = status.lower()
            if s.startswith("up"):
                cls = "RESTARTING" if "starting" in s and "unhealthy" in s else "RUNNING"
                if "restarting" in s:
                    cls = "RESTARTING"
            elif any(x in s for x in ("exited", "created", "dead", "configured")):
                cls = "DEAD"
            else:
                cls = "OTHER"
            out["containers"][name] = {"class": cls, "status": status,
                                       "image": image, "created": created}
    # managed names: quadlet basename AND ContainerName= override, plus
    # systemd- prefixed variants (e.g. chaba-postgres.container declares
    # ContainerName=chaba-postgres-16 — basename matching alone
    # false-positives, found 2026-12-06 first sweep)
    managed_names = set()
    for q in out["quadlets"]:
        b, _, cn = q.partition("|")
        for n in {b, cn or b}:
            managed_names.add(n)
            managed_names.add("systemd-" + n)
    import re as _re
    from datetime import datetime as _dt, timezone as _tz
    rand_name = _re.compile(r"^[a-z]+_[a-z]+$")
    import fnmatch as _fn
    allow = UNMANAGED_ALLOWLIST.get(host, [])
    for name, c in out["containers"].items():
        if c["class"] in ("RUNNING", "RESTARTING"):
            c["managed"] = (name in managed_names
                            or any(_fn.fnmatchcase(name, p) for p in allow))
            # ephemeral: docker-random name (adjective_noun) created <2h ago
            # — CI/dispatch churn, not drift (OPS-1935 triage 2026-12-06)
            if (not c["managed"]) and rand_name.match(name):
                try:
                    # podman CreatedAt: "YYYY-MM-DD HH:MM:SS.nsec +ZZZZ +ZZ"
                    raw = c.get("created", "")
                    m = _re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})"
                                  r".*?([+-])(\d{2})(\d{2})", raw)
                    if m:
                        from datetime import timedelta as _td
                        sign = 1 if m.group(3) == "+" else -1
                        tz = _tz(_td(hours=sign * int(m.group(4)),
                                     minutes=sign * int(m.group(5))))
                        ts = _dt.strptime(m.group(1) + " " + m.group(2),
                                          "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)
                        age_h = (_dt.now(_tz.utc) - ts).total_seconds() / 3600
                        if age_h < 2:
                            c["class"] = "EPHEMERAL"
                            c["managed"] = True
                except Exception:
                    pass
    return out


def signature(report: dict) -> str:
    slim = {}
    for h, c in report.items():
        if h.startswith("_") or not isinstance(c, dict) or "__SSH_ERROR__" in c:
            continue
        slim[h] = {n: v["class"] + ("" if v.get("managed", True) else ":unmanaged")
                   for n, v in c["containers"].items()}
    return hashlib.sha256(json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


def post_inbox(report: dict):
    lines = [f"podman-census-audit {report.get('_ts', '')}"]
    for h, c in sorted(report.items()):
        if h.startswith("_"):
            continue
        if "__SSH_ERROR__" in c:
            lines.append(f"{h}: UNREACHABLE")
            continue
        cls_count = {}
        for v in c["containers"].values():
            cls_count[v["class"]] = cls_count.get(v["class"], 0) + 1
        unmg = [n for n, v in c["containers"].items()
                if v["class"] in ("RUNNING", "RESTARTING")
                and v.get("managed") is False]
        lines.append(
            f"{h}: {len(c['containers'])} containers "
            f"(quadlets={len(c['quadlets'])}) "
            + " ".join(f"{k.lower()}={v}" for k, v in sorted(cls_count.items()))
            + (f" UNMANAGED={len(unmg)}" if unmg else ""))
        for n, v in sorted(c["containers"].items()):
            if v["class"] == "DEAD":
                lines.append(f"  DEAD {n} [{v['status']}] {v['image']}")
        for n in unmg:
            lines.append(f"  UNMANAGED {n} [{c['containers'][n]['status']}]")
    body = {"text": "\n".join(lines)[:3500],
            "label": "podman-census-audit", "priority": "low",
            "tags": ["ops", "containers", "drift"], "owner": "tony"}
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

    report = {h: host_census(h) for h in hosts}
    report["_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True))
        return
    print(f"podman-census-audit {report['_ts']}")
    for h, c in report.items():
        if h.startswith("_"):
            continue
        if "__SSH_ERROR__" in c:
            print(f"  {h}: UNREACHABLE")
            continue
        counts = {}
        for v in c["containers"].values():
            counts[v["class"]] = counts.get(v["class"], 0) + 1
        unmg = sum(1 for v in c["containers"].values()
                   if v["class"] in ("RUNNING", "RESTARTING")
                   and v.get("managed") is False)
        print(f"  {h}: {len(c['containers'])} containers "
              f"(quadlets={len(c['quadlets'])}) "
              + " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
              + (f" unmanaged={unmg}" if unmg else ""))
        for n, v in sorted(c["containers"].items()):
            if v["class"] == "DEAD":
                print(f"      DEAD {n} [{v['status']}]")
            elif v.get("managed") is False and v["class"] != "DEAD":
                print(f"      UNMANAGED {n} [{v['status']}]")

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
