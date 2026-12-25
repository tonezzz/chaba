#!/usr/bin/env python3
"""card_json — fast loader for kanban card YAMLs (KNB-3146).

Every board sweep used to pay ~15s of PyYAML per run re-parsing the
same ~1,160 card files. `cards-dump` (Rust: rayon + serde_yaml) parses
them in ~0.3s and emits normalized JSON; json.load reads it in ~0.2s —
~30-80x end to end with equivalent card dicts (verified 1164/1168
identical; the 4 diffs are timestamp-representation only, and all
consumers str() their timestamps anyway).

load_cards(cards_dir) returns [(path, card), ...] sorted by filename —
the same shape as `sorted(dir.glob("*.yml"))` + yaml.safe_load, minus
the per-file `or {}`/isinstance boilerplate. Any failure (binary
missing, timeout, bad JSON, CARDS_DUMP=0) falls back to the YAML loop
silently — correctness never depends on the fast path.

Env:
  CARDS_DUMP=0         force the YAML path
  CARDS_DUMP_BIN=PATH  explicit binary (default: PATH lookup, then the
                       repo's rust/board-scan target dir)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]


def _binary() -> str | None:
    env = os.environ.get("CARDS_DUMP_BIN")
    if env:
        return env
    found = shutil.which("cards-dump")
    if found:
        return found
    target = REPO / "rust" / "board-scan"
    # dist/ holds the committed prebuilt binaries (sync-runner-tools also
    # installs them to ~/.local/bin) — present in every checkout the moment
    # repo-sync lands, no cargo build or tool-sync wait needed.
    for cand in (target / "dist" / "cards-dump",):
        if cand.exists():
            return str(cand)
    for profile in ("release", "debug"):
        for cand in sorted(target.glob(f"target/*/{profile}/cards-dump")) + [
                target / "target" / profile / "cards-dump"]:
            if cand.exists():
                return str(cand)
    return None


def _dump(cards_dir: Path) -> list[tuple[Path, dict]] | None:
    if os.environ.get("CARDS_DUMP", "1").lower() in ("0", "off", "false"):
        return None
    binary = _binary()
    if not binary:
        return None
    try:
        r = subprocess.run(
            [binary, "--cards-dir", str(cards_dir)],
            capture_output=True, timeout=30)
        if r.returncode != 0:
            return None
        rows = json.loads(r.stdout).get("cards")
        if not isinstance(rows, list):
            return None
        out = []
        for row in rows:
            f, c = row.get("file"), row.get("card")
            if not isinstance(f, str) or not isinstance(c, dict):
                continue
            out.append((cards_dir / f, c))
        out.sort(key=lambda t: t[0].name)
        return out
    except Exception:
        return None


def _yaml(cards_dir: Path) -> list[tuple[Path, dict]]:
    out = []
    for p in sorted(cards_dir.glob("*.yml")):
        try:
            c = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        if isinstance(c, dict):
            out.append((p, c))
    return out


def load_cards(cards_dir) -> list[tuple[Path, dict]]:
    """[(path, card_dict)] sorted by filename. Fast JSON path with
    silent YAML fallback — drop-in for the glob+safe_load loop."""
    cards_dir = Path(cards_dir)
    rows = _dump(cards_dir)
    return rows if rows is not None else _yaml(cards_dir)
