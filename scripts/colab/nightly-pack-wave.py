#!/usr/bin/env python3
"""nightly-pack-wave — stage manifest packs to the Colab T4 lane nightly.

Reads scripts/colab/nightly-wave.yml next to this script and, for each
enabled entry, optionally refreshes the pack's inputs then runs
scripts/ada/nest-pack-submit.py <pack-dir> (validates pack.yml and
rclone-pushes to gdrive:ada-nest/packs/<name>/). The Colab lane arbiter
claims staged packs on its next demand tick — this script only produces;
it never talks to Colab or the board directly.

Run on a host with: rclone gdrive: configured + ssh to idc03 for the
cards-refresh prepare step (tony-dell, con01). Wired as a systemd user
timer (ssot.jobs.yml entry `colab-nightly-pack-wave`).

Usage:
  nightly-pack-wave.py [--dry-run] [--only <pack>] [--manifest <path>]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_MANIFEST = HERE / "nightly-wave.yml"
SUBMIT = REPO / "scripts" / "ada" / "nest-pack-submit.py"
BOARD_CLI = REPO / "scripts" / "board" / "board-cli.py"
PACKS_DIR = HERE / "packs"
REMOTE = "gdrive:ada-nest"

SCORE_COLUMNS = {"backlog", "review"}


def die(msg):
    print(f"nightly-pack-wave: {msg}", file=sys.stderr)
    sys.exit(1)


def load_manifest(path: Path) -> list[dict]:
    try:
        import yaml
    except ImportError:
        die("pyyaml required — pip install pyyaml")
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except Exception as e:
        die(f"bad manifest {path}: {e}")
    packs = data.get("packs")
    if not isinstance(packs, list):
        die(f"{path}: missing 'packs' list")
    return packs


def rclone_ls(remote_path: str) -> list[str]:
    """List names under a Drive path; [] on missing/error."""
    r = subprocess.run(
        ["rclone", "lsf", remote_path, "--max-depth", "1"],
        capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return []
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def pack_done_on_drive(name: str) -> bool:
    return "verdict.json" in rclone_ls(f"{REMOTE}/packs/{name}/out/")


def cards_refresh(pack_dir: Path) -> int:
    """Rebuild inputs/cards.jsonl from board-api via idc03.

    Same dump shape the pilot used: cards in backlog|review columns,
    trimmed fields, spec capped at 1200 chars.
    """
    out = pack_dir / "inputs" / "cards.jsonl"
    r = subprocess.run(
        [sys.executable, str(BOARD_CLI), "--ssh", "idc03", "get",
         "--limit", "2000"],
        capture_output=True, text=True, timeout=120, cwd=REPO)
    if r.returncode != 0:
        die(f"board-cli cards fetch failed: {r.stderr[:300] or r.stdout[:300]}")
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        die("board-cli returned non-JSON")
    cards = data.get("cards") or []
    rows = []
    for c in cards:
        if c.get("column") not in SCORE_COLUMNS:
            continue
        spec = c.get("spec") or ""
        if isinstance(spec, dict):
            spec = json.dumps(spec)
        rows.append({
            "id": c.get("id"), "ref": c.get("ref"),
            "column": c.get("column"),
            "title": (c.get("title") or "")[:200],
            "priority": c.get("priority"),
            "tags": c.get("tags") or [],
            "spec": str(spec)[:1200],
        })
    if not rows:
        die("cards-refresh produced 0 rows — refusing to stage empty input")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"cards-refresh: {len(rows)} cards -> {out}", flush=True)
    return len(rows)


PREPARES = {"cards-refresh": cards_refresh}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = ap.parse_args()

    entries = load_manifest(args.manifest)
    rc = 0
    for e in entries:
        name = e.get("pack")
        if not name:
            die("manifest entry missing 'pack'")
        if args.only and name != args.only:
            continue
        if not e.get("enabled", True):
            print(f"{name}: disabled — skip", flush=True)
            continue
        pack_dir = PACKS_DIR / name
        if not (pack_dir / "pack.yml").is_file():
            print(f"{name}: no pack.yml at {pack_dir} — skip", flush=True)
            rc = 1
            continue
        if not e.get("repeat", True) and pack_done_on_drive(name):
            print(f"{name}: already done on Drive — skip", flush=True)
            continue
        prep = e.get("prepare")
        if prep:
            fn = PREPARES.get(prep)
            if fn is None:
                die(f"{name}: unknown prepare {prep!r}")
            if not args.dry_run:
                fn(pack_dir)
            else:
                print(f"{name}: would run prepare {prep}", flush=True)
        cmd = [sys.executable, str(SUBMIT), str(pack_dir)]
        if args.dry_run:
            cmd.append("--dry-run")
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=600, cwd=REPO)
        tail = (r.stdout + r.stderr).strip().splitlines()
        print(f"{name}: submit rc={r.returncode} "
              f"{tail[-1] if tail else ''}", flush=True)
        if r.returncode != 0:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
