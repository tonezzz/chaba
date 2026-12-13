#!/usr/bin/env python3
"""mddb-plane-guard — flag :11023 literals near migrated MDDB collections.

Post MEM-0545 split, :11023 is the memory plane only (ada-ha-bank-*,
devin-lesson-bank, misc). Content (:11027), ops (:11025) and logs (:11026)
collections must never default to :11023 — every pre-split default was a
straggler that silently wrote residue (ADA-2261, MEM-2252, MEM-2263).

A file is suspicious when it mentions :11023 AND any migrated collection
name. Hits are warnings for human review — legit uses (comments
documenting the split, bank-plane code, this guard) are expected; the
value is catching NEW stragglers at commit time, not zero output.

Usage:
  mddb-plane-guard.py [repo_dir ...] [--units-dir DIR] [--strict] [--staged]
Defaults: chaba repo root + ../ada-voice when present.
--staged scans only `git diff --cached` files in the cwd repo — the
pre-commit hook mode; repo_dir args are ignored.
Advisory by default (exit 0) — hits need human review; false positives
are expected for bank-plane files that mention migrated names in passing.
--strict exits 1 on any hit for CI gating once the backlog is triaged.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

LEADER = re.compile(r"11023")
# Real migrated collections only — bare prefixes like chaba-/kb- produced
# hostname collisions (chaba-tony-dell, chaba-h3, chaba-vault) and the
# `documents` JSON response key produced .get("documents") false hits.
MIGRATED = re.compile(
    r"ada-cms-[\w-]*|kb-[\w-]*"
    r"|chaba-(?:lessons|docs|architecture|archive|glossary)[\w-]*"
    r"|ada-ha-events[\w-]*|ada-ha-actions[\w-]*|ada-ha-snapshots[\w-]*"
    r"|ada-ha-recall-summary[\w-]*|ada-ha-scenario-reports"
    r"|host-logs[\w-]*|device-telemetry|infrastructure-ssot|devin-kb")
# "documents" only counts in collection context — response payloads use
# it as a plain JSON key too often.
DOCS_COLL = re.compile(
    r"collection[^\n]{0,40}[\"']documents[\"']"
    r"|[\"']documents[\"'][^\n]{0,40}collection", re.I)
SCAN_EXT = {".py", ".sh", ".mjs", ".js", ".yml", ".yaml", ".service",
            ".timer", ".toml", ".cfg", ".ini", ".json"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv",
             "evals", "backups", "dist", "build", "docs", "tests",
             "bench", "results", ".dispatch-scratch", ".triage"}
# Plane-aware markers: a file referencing any of these routes collections
# correctly and is exempt — the whole point of the guard is catching
# files that CAN'T route (single-plane :11023 defaults).
PLANE_AWARE = re.compile(
    r"1102[4567]|MDDB_OPS_URL|MDDB_CMS_URL|MDDB_LOGS_URL"
    r"|plane_base_for|mddb_planes|is_ops_collection|is_cms_collection"
    r"|is_logs_collection|MDDB_OPS|MDDB_CMS")
# Files whose :11023 references are the plane definitions themselves or
# reviewed-legit bank-plane/infra uses (verdicts in MEM-2264 triage).
ALLOW = {
    "scripts/ops/mddb-plane-residue-cleanup.py",
    "scripts/audit/mddb-plane-guard.py",
    "apps/obsidian/server.py",            # memory vault = banks :11023
    "scripts/ops/process-catalog-report.py",  # port-regex scanner, not a client
    "scripts/devnest/verify-opencode-models.py",  # ocb-model-verify lives :11023
    "ansible/files/antigravity/agy-readonly/server.py",  # generic proxy — MEM-2249 boundary class
    "stacks/web/public/apps/routes.json",  # eye-mddb app route on mddb host
}


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in SCAN_EXT \
                and p.suffix not in {"", ".service", ".timer"}:
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        yield p


def scan_file(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    if rel in ALLOW or path.name == "mddb_planes.py":
        return []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return []
    if PLANE_AWARE.search(text):
        return []
    has_leader = False
    migrated_lines = []
    leader_lines = []
    for i, line in enumerate(text.splitlines(), 1):
        if LEADER.search(line):
            has_leader = True
            leader_lines.append(i)
        if MIGRATED.search(line) or DOCS_COLL.search(line):
            migrated_lines.append(i)
    if not has_leader or not migrated_lines:
        return []
    return [f"{rel}:{i}" for i in leader_lines]


def scan_units(units_dir: Path) -> list[str]:
    hits = []
    for p in sorted(units_dir.glob("*.service")) + \
            sorted(units_dir.glob("*.timer")):
        try:
            for i, line in enumerate(p.read_text(errors="replace")
                                     .splitlines(), 1):
                if "MDDB_BASE_URL" in line and "11023" in line:
                    hits.append(f"{p.name}:{i}")
        except OSError:
            pass
    return hits


def staged_files(root: Path) -> list[Path]:
    """`git diff --cached --name-only` under root, existing files only."""
    import subprocess
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached",
             "--name-only", "--diff-filter=ACM"],
            capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    files = []
    for rel in out.stdout.splitlines():
        p = root / rel
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.suffix in SCAN_EXT or p.suffix in {"", ".service", ".timer"}:
            files.append(p)
    return files


def main() -> int:
    strict = "--strict" in sys.argv
    staged = "--staged" in sys.argv
    units_dir = None
    skip = False
    args = []
    for a in sys.argv[1:]:
        if skip:
            skip = False
            continue
        if a == "--units-dir":
            skip = True
            continue
        if a.startswith("--"):
            continue
        args.append(a)
    if "--units-dir" in sys.argv:
        i = sys.argv.index("--units-dir")
        units_dir = Path(sys.argv[i + 1])
    here = Path(__file__).resolve()
    chaba = here.parents[2]
    findings: list[str] = []
    if staged:
        root = Path.cwd().resolve()
        for p in staged_files(root):
            findings.extend(scan_file(p, root))
    else:
        roots = [Path(a).resolve() for a in args] or [
            chaba, chaba.parent / "ada-voice"]
        for root in roots:
            if not root.is_dir():
                continue
            for p in iter_files(root):
                findings.extend(scan_file(p, root))
    if units_dir and units_dir.is_dir():
        findings.extend(scan_units(units_dir))
    for f in findings:
        print(f"FLAG {f}")
    print(f"mddb-plane-guard: {len(findings)} hit(s)")
    return 1 if (strict and findings) else 0


if __name__ == "__main__":
    sys.exit(main())
