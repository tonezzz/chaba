#!/usr/bin/env python3
"""unit-map-drift.py — source/CI guard for service-unit rename/repoint drift.

CI companion to scripts/deploy/deploy-map-audit.py (which compares deploy
maps to *live* systemctl state daily). That lane reports drift after merge;
this one fails the PR *before* merge, using only repo source — no ssh, no
hosts, no secrets.

Two checks:

  static (always):
    every unit named by a deploy map must still be declared somewhere in
    the repo (a systemd/stacks unit file, a quadlet .container — which
    generates <stem>.service — or a unit token in a service/lanes/audit/
    jobs SSOT file). A unit renamed/deleted in the repo but left in a
    deploy map is a stale reference: the deploy would restart/skip a name
    that no longer exists (the 2026-12-14 ada-ha-michael incident class).

  diff (--base <git-ref>):
    a PR that renames, deletes or repoints a service unit (ExecStart /
    ExecStartPre / ExecStop / WorkingDirectory / EnvironmentFile / podman
    --name / quadlet service_unit) and touches a unit that a deploy map
    referenced at the base ref MUST also update at least one deploy-map
    source AND the SSOT (services/lanes/audit/jobs, or the generated job
    units) in the same PR. Otherwise the map/SSOT drift reaches a deploy.

Reuses deploy-map-audit.py's tolerant map parsers as the single source of
truth for "what does each deploy path claim". Read-only: only git reads.

Usage:
  python3 scripts/ops/unit-map-drift.py                       # static only
  python3 scripts/ops/unit-map-drift.py --base origin/master  # + PR diff
  python3 scripts/ops/unit-map-drift.py --repo /path --base HEAD~1 --json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]

# Deploy-map sources — the hard-coded unit maps a deploy actually reads.
MAP_FILES = (
    "scripts/deploy-ada.sh",
    "scripts/ops/deploy-diff.sh",
    "scripts/home-assistant/deploy-mn-ha-dev.sh",
    "scripts/home-assistant/promote-lane.sh",
)

# SSOT that declares deploy-relevant services. systemd/generated/ is the
# derived jobs-catalog artifact, accepted as SSOT evidence for job units.
SSOT_FILES = (
    "docs/ssot/infrastructure/ssot.services.yml",
    "docs/ssot/infrastructure/ssot.audit.hosts.yml",
    "docs/ssot/infrastructure/ssot.jobs.yml",
    "docs/ssot/infrastructure/ssot.home-assistant.instances.yml",
    "docs/ssot/infrastructure/ssot.home-assistant.lanes.yml",
)
SSOT_DIRS = ("systemd/generated/",)

UNIT_SUFFIXES = (".service", ".timer", ".container")
UNIT_TOKEN = re.compile(r"[a-z0-9][\w.@-]*\.(?:service|timer|container)")
REPOINT_FIELD = re.compile(
    r"^\s*(?:ExecStart(?:Pre|Post)?|ExecStop(?:Post)?|ExecReload"
    r"|WorkingDirectory|EnvironmentFile)(?:\s*=|:\s)"
    r"|^\s*(?:service_unit|container_unit)\s*[:=]"
    r"|--name[ =\s]")
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "reports"}


def _finding(findings, sev, check, subject, detail):
    findings.append({"severity": sev, "check": check,
                     "subject": subject, "detail": detail})


def _load_dma(repo: Path):
    """Load deploy-map-audit.py with its path constants rooted at `repo`.

    Reusing its parsers (rather than copying the regexes) keeps 'what the
    deploy maps claim' defined in one place — a map-shape change surfaces
    as MAP-UNPARSEABLE in both the live audit and this guard.
    """
    spec = importlib.util.spec_from_file_location(
        "unit_map_dma", repo / "scripts/deploy/deploy-map-audit.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["unit_map_dma"] = mod
    spec.loader.exec_module(mod)
    mod.REPO = repo
    mod.DEPLOY_ADA = repo / "scripts/deploy-ada.sh"
    mod.DEPLOY_DIFF = repo / "scripts/ops/deploy-diff.sh"
    mod.DEPLOY_MN_HA_DEV = repo / "scripts/home-assistant/deploy-mn-ha-dev.sh"
    mod.PROMOTE_LANE = repo / "scripts/home-assistant/promote-lane.sh"
    mod.SERVICES_YML = repo / "docs/ssot/infrastructure/ssot.services.yml"
    mod.INSTANCES_YML = (repo / "docs/ssot/infrastructure"
                         "/ssot.home-assistant.instances.yml")
    mod.LANES_YML = (repo / "docs/ssot/infrastructure"
                     "/ssot.home-assistant.lanes.yml")
    return mod


def map_references(repo: Path, findings: list) -> set:
    dma = _load_dma(repo)
    bad = []
    maps = dma.collect_maps(bad)
    for msg in bad:
        _finding(findings, "FAIL", "map-parse", "deploy-map", msg)
    return {u for slot in maps.values() for u in slot["units"]
            if u.endswith(".service")}


def declarations(repo: Path) -> set:
    """Unit names declared in repo source (files + SSOT tokens)."""
    names = set()
    for p in repo.rglob("*"):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(repo).parts):
            continue
        if p.suffix in UNIT_SUFFIXES:
            names.add(p.name)
            if p.suffix == ".container":
                names.add(p.stem + ".service")  # quadlet-generated unit
    for rel in SSOT_FILES:
        p = repo / rel
        if p.is_file():
            names.update(UNIT_TOKEN.findall(p.read_text(errors="replace")))
    return names


def ssot_text(repo: Path) -> str:
    chunks = []
    for rel in SSOT_FILES:
        p = repo / rel
        if p.is_file():
            chunks.append(p.read_text(errors="replace"))
    return "\n".join(chunks)


def check_static(repo: Path, findings: list, refs: set) -> None:
    declared = declarations(repo)
    for name in sorted(refs - declared):
        _finding(findings, "FAIL", "stale-map-unit", name,
                 "deploy map names this unit but no repo unit file, "
                 "quadlet or SSOT declaration exists — rename/deletion "
                 "left the map stale")


def _git(repo: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout


def _git_hit(repo: Path, base: str, name: str, paths) -> bool:
    """Did `name` appear in any of `paths` at the base ref?"""
    r = subprocess.run(
        ["git", "-C", str(repo), "grep", "-l", "-F", name, base, "--",
         *paths], capture_output=True, text=True)
    return r.returncode == 0


def _base_unit(path: str) -> str:
    return Path(path).name


def _is_unit_path(path: str) -> bool:
    return path.endswith(UNIT_SUFFIXES) or path.endswith("stack.yml")


def _parse_diff(repo: Path, base: str):
    """-> (changed_paths, rename_events, repoint_events, delete_events)."""
    status = _git(repo, "diff", "--name-status", "-M", base, "--")
    changed, renames, deletes = [], [], []
    for line in status.splitlines():
        fields = line.split("\t")
        if len(fields) < 2:
            continue
        code, path = fields[0], fields[-1]
        changed.append(path)
        if code.startswith("R") and len(fields) >= 3 and _is_unit_path(path):
            old = fields[1]
            if _is_unit_path(old):
                renames.append((_base_unit(old), _base_unit(path), path))
        elif code == "D" and _is_unit_path(path):
            deletes.append((_base_unit(path), path))

    # Repoint = a line that changes what code/checkout a unit runs.
    # Track names on BOTH the removed and added lines: a quadlet
    # `service_unit: old.service` -> `service_unit: new.service` must be
    # relevant via the old (mapped) name even after the rename.
    repoint_names = {}
    unit_paths = [p for p in changed if _is_unit_path(p)]
    if unit_paths:
        patch = _git(repo, "diff", "-U0", base, "--", *unit_paths)
        current = None
        for line in patch.splitlines():
            if line.startswith("+++ b/"):
                current = line[6:]
            elif line.startswith(("+", "-")) and not line.startswith(
                    ("+++", "---")) and current and REPOINT_FIELD.search(line[1:]):
                # An explicit unit token wins; otherwise the unit file's
                # own basename is the repointed unit (self-repoint).
                named = UNIT_TOKEN.findall(line[1:])
                repoint_names.setdefault(current, set()).update(
                    named or [_base_unit(current)])
    repoints = sorted((name, path) for path, names in repoint_names.items()
                      for name in names)
    return changed, renames, repoints, deletes


def check_diff(repo: Path, base: str, findings: list, refs: set,
               ssot: str) -> None:
    try:
        changed, renames, repoints, deletes = _parse_diff(repo, base)
    except RuntimeError as e:
        _finding(findings, "FAIL", "git-diff", base, f"cannot diff base: {e}")
        return

    guard_files = [*MAP_FILES, *SSOT_FILES]
    map_touched = any(p in MAP_FILES for p in changed)
    ssot_touched = any(p in SSOT_FILES or p.startswith(SSOT_DIRS)
                       for p in changed)

    events = []
    for old, new, path in renames:
        events.append(("rename", [old, new], f"{old} -> {new}"))
    for name, path in deletes:
        events.append(("delete", [name], f"{name} deleted"))
    for name, path in repoints:
        events.append(("repoint", [name], f"{name} repointed"))

    for kind, names, label in events:
        relevant = [n for n in names
                    if n in refs or n in ssot
                    or _git_hit(repo, base, n, guard_files)]
        if not relevant:
            continue  # not a deploy-relevant unit — no map obligation
        # Only a unit an actual deploy map names obliges a deploy-map
        # edit; an SSOT-only mention (e.g. a job moved between hosts)
        # just needs the SSOT updated.
        map_relevant = any(
            n in refs or _git_hit(repo, base, n, MAP_FILES)
            for n in relevant)
        ssot_relevant = any(
            n in ssot or _git_hit(repo, base, n, SSOT_FILES)
            for n in relevant)
        missing = []
        if map_relevant and not map_touched:
            missing.append("deploy map")
        if ssot_relevant and not ssot_touched:
            missing.append("SSOT")
        if missing:
            _finding(findings, "FAIL", "unit-map-drift", label,
                     f"service unit {kind} touches a deploy-mapped unit "
                     f"({', '.join(sorted(set(relevant)))}) but the PR "
                     f"did not update {' and '.join(missing)} — "
                     "map drift would reach a deploy")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=REPO,
                    help="repo root (default: this script's repo)")
    ap.add_argument("--base", default=None,
                    help="git ref to diff against (CI: origin/master). "
                         "Omit for static-only check.")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    repo = args.repo.resolve()

    findings = []
    refs = map_references(repo, findings)
    check_static(repo, findings, refs)
    if args.base:
        check_diff(repo, args.base, findings, refs, ssot_text(repo))

    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            if f["severity"] == "OK":
                continue
            print(f"{f['severity']:4} {f['check']:16} {f['subject']}: "
                  f"{f['detail']}")
        n = sum(1 for f in findings if f["severity"] == "FAIL")
        print(f"=== unit-map-drift: {len(refs)} mapped units, {n} fail ===")
    return 1 if any(f["severity"] == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
