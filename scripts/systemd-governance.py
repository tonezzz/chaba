#!/usr/bin/env python3
"""systemd-governance — render ssot.systemd-governance.yml -> drop-in plan.

Reads docs/ssot/infrastructure/ssot.systemd-governance.yml (classes +
per-host unit->class map) plus docs/ssot/infrastructure/ssot.jobs.yml
(job_fleet: batch derives every enabled dispatch:systemd job unit for
the host) and emits the desired systemd drop-in files as JSON.

The ansible playbook playbooks/systemd-governance.yml consumes this via
`lookup('pipe', ...)` — this script is the single renderer so the plan
is unit-testable outside ansible (same pattern as render-jobs.py).

Usage:
  systemd-governance.py --host idc03     # JSON list of drop-in items
  systemd-governance.py --all            # JSON {host: [items]}
  systemd-governance.py --check          # validate manifests (CI)

Item shape:
  {"scope": "user"|"system", "unit": "ollama.service",
   "class": "inference", "dir": "<abs drop-in dir>",
   "path": "<abs drop-in file>", "content": "<file body>"}

Only cpu_weight/io_weight (+ optional memory_max/oom_preference when a
class declares them) are rendered — memory caps stay owned by the
existing 60-idc03-memory.conf / unit.control mechanisms.

`--class-units --host <h>` emits the same plan aggregated for consumers
that need unit NAMES per class instead of drop-in contents (the
emergency-watchdog brake lists):
  {"user":   {"batch": ["a.service", ...], "inference": [...]},
   "system": {"inference": [...]}}
Only classes actually declared for the host appear.
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
GOV_SSOT = REPO / "docs/ssot/infrastructure/ssot.systemd-governance.yml"
JOBS_SSOT = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"

REMOTE_HOME = "/home/tony"  # ansible_user is tony on every governed host
USER_UNIT_DIR = f"{REMOTE_HOME}/.config/systemd/user"
SYSTEM_UNIT_DIR = "/etc/systemd/system"

# ssot.jobs.yml host keys -> ansible inventory names where they differ.
JOB_HOST_MAP = {"tony_dell": "tony-dell", "tony_omen": "tony-omen",
                "macbook": "tony-macbook"}

HEADER = (
    "# Managed by ansible playbooks/systemd-governance.yml — rendered\n"
    "# from docs/ssot/infrastructure/ssot.systemd-governance.yml\n"
    "# (class {cls}). Do not edit on host.\n"
)


def job_host_key(ansible_host: str) -> str:
    """ansible inventory name -> ssot.jobs.yml host key."""
    for jk, ah in JOB_HOST_MAP.items():
        if ah == ansible_host:
            return jk
    return ansible_host


def load_jobs(path=JOBS_SSOT):
    return yaml.safe_load(Path(path).read_text())


def job_units_for_host(man, ansible_host: str) -> list:
    """Enabled dispatch:systemd job ids for this host (unit = <id>.service).

    `enabled` is absent on most jobs (missing == enabled); only an
    explicit `enabled: false` excludes."""
    key = job_host_key(ansible_host)
    return sorted(
        j["id"] for j in man.get("jobs", [])
        if j.get("host") == key
        and j.get("dispatch") == "systemd"
        and j.get("enabled") is not False
    )


def class_props(cls: dict) -> list:
    """[Service] property lines declared by a class, in stable order."""
    props = []
    if "cpu_weight" in cls:
        props.append(f"CPUWeight={cls['cpu_weight']}")
    if "io_weight" in cls:
        props.append(f"IOWeight={cls['io_weight']}")
    if "memory_max" in cls:
        props.append(f"MemoryMax={cls['memory_max']}")
    if "oom_preference" in cls:
        props.append(f"ManagedOOMPreference={cls['oom_preference']}")
    return props


def render_item(scope: str, unit: str, cls_name: str, cls: dict) -> dict:
    base = SYSTEM_UNIT_DIR if scope == "system" else USER_UNIT_DIR
    d = f"{base}/{unit}.d"
    path = f"{d}/{cls['dropin']}"
    body = HEADER.format(cls=cls_name) + "[Service]\n"
    body += "\n".join(class_props(cls)) + "\n"
    return {"scope": scope, "unit": unit, "class": cls_name,
            "unit_path": f"{base}/{unit}",
            "dir": d, "path": path, "content": body}


def plan_host(gov: dict, host_cfg: dict, man=None) -> list:
    """Desired drop-ins for one ansible host. Explicit `units` /
    `system_units` win over job_fleet derivation on name collision."""
    classes = gov.get("classes") or {}
    items = []
    seen = set()

    def emit(scope, unit, cls_name):
        cls = classes.get(cls_name)
        if cls is None:
            raise ValueError(f"{host}: unknown class {cls_name!r} for {unit}")
        if cls.get("dropin") is None:
            raise ValueError(f"class {cls_name!r} has no dropin filename")
        key = (scope, unit, cls["dropin"])
        if key in seen:
            return
        seen.add(key)
        items.append(render_item(scope, f"{unit}.service", cls_name, cls))

    for unit, cls_name in (host_cfg.get("units") or {}).items():
        emit("user", unit, cls_name)
    for unit, cls_name in (host_cfg.get("system_units") or {}).items():
        emit("system", unit, cls_name)

    fleet_cls = host_cfg.get("job_fleet")
    if fleet_cls:
        if man is None:
            man = load_jobs()
        explicit = set((host_cfg.get("units") or {}))
        for jid in job_units_for_host(man, host_cfg.get("_ansible_host", "")):
            if jid in explicit:
                continue
            emit("user", jid, fleet_cls)
    return items


def class_units(gov: dict, host_cfg: dict, man=None) -> dict:
    """Aggregate plan_host output into {scope: {class: [units]}}."""
    out: dict = {}
    for item in plan_host(gov, host_cfg, man):
        scope = out.setdefault(item["scope"], {})
        scope.setdefault(item["class"], []).append(item["unit"])
    for scope in out.values():
        for units in scope.values():
            units.sort()
    return out


def validate(gov: dict, man=None) -> list:
    errs = []
    classes = gov.get("classes") or {}
    if not classes:
        errs.append("no classes declared")
    for cname, cls in classes.items():
        for f in ("cpu_weight", "io_weight", "dropin"):
            if f not in cls:
                errs.append(f"class {cname}: missing {f}")
        if "cpu_weight" in cls and not (1 <= int(cls["cpu_weight"]) <= 10000):
            errs.append(f"class {cname}: cpu_weight out of range")
        if "io_weight" in cls and not (1 <= int(cls["io_weight"]) <= 10000):
            errs.append(f"class {cname}: io_weight out of range")
        if cls.get("dropin") and "/" in cls["dropin"]:
            errs.append(f"class {cname}: dropin must be a filename")
    hosts = gov.get("hosts") or {}
    if not hosts:
        errs.append("no hosts declared")
    if man is None:
        man = load_jobs()
    jobs_repo = set((man.get("config") or {}).get("repo") or {})
    for h, cfg in hosts.items():
        if cfg.get("job_fleet") and job_host_key(h) not in jobs_repo:
            errs.append(f"{h}: job_fleet set but {job_host_key(h)} "
                        "not in ssot.jobs.yml config.repo")
        for scope_key in ("units", "system_units"):
            for unit, cls_name in (cfg.get(scope_key) or {}).items():
                if cls_name not in classes:
                    errs.append(f"{h}.{scope_key}.{unit}: unknown class "
                                f"{cls_name!r}")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", help="ansible inventory hostname")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--class-units", action="store_true",
                    help="with --host: emit {scope:{class:[units]}} "
                         "instead of drop-in items")
    ap.add_argument("--gov", default=str(GOV_SSOT))
    ap.add_argument("--jobs", default=str(JOBS_SSOT))
    args = ap.parse_args()

    gov = yaml.safe_load(Path(args.gov).read_text())
    man = load_jobs(args.jobs)

    if args.check:
        errs = validate(gov, man)
        if errs:
            for e in errs:
                print(f"ERR {e}")
            return 2
        n = sum(len(plan_host(gov, {**cfg, "_ansible_host": h}, man))
                for h, cfg in (gov.get("hosts") or {}).items())
        print(f"OK {len(gov.get('hosts') or {})} hosts, "
              f"{len(gov.get('classes') or {})} classes, {n} drop-ins")
        return 0

    hosts = gov.get("hosts") or {}
    if args.host:
        cfg = hosts.get(args.host)
        if cfg is None:
            print("{}" if args.class_units else "[]")
            return 0
        cfg = dict(cfg)
        cfg["_ansible_host"] = args.host
        if args.class_units:
            print(json.dumps(class_units(gov, cfg, man)))
        else:
            print(json.dumps(plan_host(gov, cfg, man)))
        return 0

    if args.all:
        out = {}
        for h, cfg in hosts.items():
            cfg = dict(cfg)
            cfg["_ansible_host"] = h
            out[h] = plan_host(gov, cfg, man)
        print(json.dumps(out))
        return 0

    ap.error("one of --host/--all/--check required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
