#!/usr/bin/env python3
"""ref-dup-audit.py — enumerate duplicate card refs and classify each
group (card kanban-ref-duplicate-burndown, 2026-12-20).

Read-only. Mirrors the ref_map scope of ssot-validate-all.mjs's
kanban_schema_lint: kanban/cards/*.yml + kanban/card-archive/*.yml
(non-recursive; cards/archive/ snapshots are reported separately since
the lint does not scan them).

Classification per group:
  terminal x terminal — every user done or under card-archive/: silent
                        history, never renumber (comms cite refs).
  live-involved       — any user in backlog/doing/review/lab (or with
                        no column): the live cards need fresh refs via
                        board-api /card-set {ref: ...}.

Usage: python3 scripts/board/ref-dup-audit.py [--json] [--archive]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
KANBAN = REPO / "docs/ssot/kanban"
TERMINAL_COLS = {"done"}


def _load(p: Path):
    try:
        d = yaml.safe_load(p.read_text())
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    if d.get("kind") == "card-history-archive":
        return None
    if "id" not in d and "title" not in d:
        return None
    return d


def _scan(subdir: str, prefix: str):
    """rel-path -> {ref, column, id} for card-like files in a dir."""
    out = {}
    d = KANBAN / subdir
    if not d.is_dir():
        return out
    for fn in sorted(d.iterdir()):
        if not fn.name.endswith(".yml"):
            continue
        data = _load(fn)
        if data is None:
            continue
        ref = data.get("ref")
        if not ref:
            continue
        out[f"{prefix}{fn.name}"] = {
            "ref": str(ref),
            "column": str(data.get("column") or ""),
            "id": str(data.get("id") or fn.stem),
        }
    return out


def _is_terminal(entry: dict, rel: str) -> bool:
    # rel shapes: cards/x.yml, card-archive/x.yml, cards/archive/x.yml
    return entry["column"] in TERMINAL_COLS or \
        "/archive/" in rel or rel.startswith("card-archive/")


def _rust_bin() -> str | None:
    env = os.environ.get("REF_DUP_AUDIT_RS")
    if env:
        return env
    import shutil
    found = shutil.which("ref-dup-audit-rs")
    if found:
        return found
    target = REPO / "rust" / "board-scan"
    # dist/ holds the committed prebuilt binaries (also installed to
    # ~/.local/bin by sync-runner-tools) — present in every checkout the
    # moment repo-sync lands, no cargo build needed.
    dist_bin = target / "dist" / "ref-dup-audit-rs"
    if dist_bin.exists():
        return str(dist_bin)
    for profile in ("release", "debug"):
        for cand in sorted(target.glob(f"target/*/{profile}/ref-dup-audit-rs")) + [
                target / "target" / profile / "ref-dup-audit-rs"]:
            if cand.exists():
                return str(cand)
    return None


def _rust_run(args) -> int | None:
    """Whole audit via ref-dup-audit-rs (byte-identical text output,
    equal --json content). Returns its exit code, or None to fall back
    to the Python scan."""
    if os.environ.get("REF_DUP_AUDIT_SCAN", "1").lower() in (
            "0", "off", "false"):
        return None
    binary = _rust_bin()
    if not binary:
        return None
    cmd = [binary, "--repo", str(REPO)]
    if args.archive:
        cmd.append("--archive")
    if args.json:
        cmd.append("--json")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    sys.stdout.buffer.write(r.stdout)
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--archive", action="store_true",
                    help="also scan kanban/cards/archive/ (terminal "
                         "snapshots the lint ref_map does not cover)")
    args = ap.parse_args()

    rc = _rust_run(args)
    if rc is not None:
        return rc

    users = _scan("cards", "cards/")
    users.update(_scan("card-archive", "card-archive/"))
    archived = _scan("cards/archive", "cards/archive/") \
        if args.archive else {}

    by_ref = collections.defaultdict(list)
    for rel, e in {**users, **archived}.items():
        by_ref[e["ref"]].append(rel)

    groups = []
    for ref, rels in sorted(by_ref.items()):
        if len(rels) < 2:
            continue
        merged = {**users, **archived}
        live = [r for r in rels if not _is_terminal(merged[r], r)]
        groups.append({
            "ref": ref,
            "live_involved": bool(live),
            "live": live,
            "users": [{"file": r, "id": merged[r]["id"],
                       "column": merged[r]["column"],
                       "terminal": _is_terminal(merged[r], r)}
                      for r in rels],
        })

    live_groups = [g for g in groups if g["live_involved"]]
    if args.json:
        print(json.dumps({"dup_groups": len(groups),
                          "live_involved": len(live_groups),
                          "groups": groups}, indent=2))
    else:
        print(f"dup groups: {len(groups)}  live-involved: "
              f"{len(live_groups)}")
        for g in groups:
            tag = "LIVE " if g["live_involved"] else "term "
            who = ", ".join(
                f"{u['id']}({u['column'] or '?'})" for u in g["users"])
            print(f"{tag} {g['ref']}: {who}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
