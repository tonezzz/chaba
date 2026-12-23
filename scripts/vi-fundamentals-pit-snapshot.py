#!/usr/bin/env python3
"""vi-fundamentals-pit-snapshot.py — PIT archive of VI fundamentals caches.

Card vi-pit-fundamentals-archive (OPS-3155, 2026-12-23). Every honest
VI scorer backtest hits the same wall: Yahoo data is current-snapshot
only. The live cache data/vi-score/fundamentals/<SYM>.json already holds
the raw quoteSummary + timeseries responses vi-score.py consumes — this
job snapshots that directory into an append-only dated store so future
scorer variants can be evaluated point-in-time.

Layout:
    data/vi-fundamentals-pit/snapshots/<YYYY-MM-DD>/
        <SYM>.json            verbatim copy of the cache file
        manifest.json         run metadata + per-symbol fetched_at

Snapshots are immutable: a second run on the same date refuses unless
--force (same-date reruns after cache refreshes would silently rewrite
history). Quarterly cadence via systemd timer
vi-fundamentals-pit-quarterly (ssot.jobs.yml); cache freshness itself is
handled upstream — vi-score-incremental-weekly now re-scores names whose
fundamentals are >75d old (OPS-3154), so at snapshot time caches are at
most ~one quarter stale, which IS the point-in-time record we want.

Delisted/suspended names stay in the archive once cached — the PIT
stock panel (data/set_pit_stocks*) already handles delist freeze on the
price side; this archive preserves their last-known fundamentals.

Usage:
    vi-fundamentals-pit-snapshot.py            # snapshot today
    vi-fundamentals-pit-snapshot.py --date 2026-12-31
    vi-fundamentals-pit-snapshot.py --force    # rewrite today's snapshot
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "vi-score" / "fundamentals"
DEST_ROOT = ROOT / "data" / "vi-fundamentals-pit" / "snapshots"


def _git_sha() -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", default=None,
                    help="snapshot date YYYY-MM-DD (default: today UTC)")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing same-date snapshot")
    args = ap.parse_args()

    run_date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dest = DEST_ROOT / run_date
    if dest.exists() and not args.force:
        print(f"snapshot {run_date} already exists — refusing to rewrite "
              f"(use --force to override)", file=sys.stderr)
        return 1
    if not SRC.is_dir():
        print(f"source cache missing: {SRC}", file=sys.stderr)
        return 1

    files = sorted(SRC.glob("*.json"))
    if not files:
        print(f"no fundamentals caches under {SRC}", file=sys.stderr)
        return 1

    dest.mkdir(parents=True, exist_ok=True)
    fetched = {}
    n_bad = 0
    for f in files:
        try:
            rec = json.loads(f.read_text())
            fetched[f.stem] = rec.get("fetched_at")
        except (OSError, json.JSONDecodeError):
            n_bad += 1
            fetched[f.stem] = None
        shutil.copy2(f, dest / f.name)

    stamps = sorted(v for v in fetched.values() if v)
    manifest = {
        "snapshot_date": run_date,
        "run_at": datetime.now(timezone.utc).isoformat(),
        "host": "tony_dell",
        "git_sha": _git_sha(),
        "source_dir": "data/vi-score/fundamentals",
        "n_files": len(files),
        "n_unreadable": n_bad,
        "fetched_at_min": stamps[0] if stamps else None,
        "fetched_at_max": stamps[-1] if stamps else None,
        "symbols": fetched,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"snapshot {run_date}: {len(files)} files "
          f"({n_bad} unreadable) -> {dest}")
    print(f"fetched_at range: {manifest['fetched_at_min']} .. "
          f"{manifest['fetched_at_max']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
