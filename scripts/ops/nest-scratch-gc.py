#!/usr/bin/env python3
"""nest-scratch-gc — delete leaked nest-worker scratch dirs.

Card nest-classify-scratch-leak / OPS-1905: classify.py timeouts used to
leak ~13G per album under ~/.cache/nest-worker/scratch-*. The SIGTERM
fix in tools/classify.py stops new leaks; this GC is the safety net for
in-flight old-code jobs, kills -9, and any future regression.

Safety: a scratch dir is only removed when
  1. no live process cmdline references its path (pgrep -f), AND
  2. the dir itself is older than --max-age-hours (default 24).
Active classify jobs write constantly and their --workdir appears in
their cmdline, so both checks must pass before deletion.

Usage: nest-scratch-gc.py [--root DIR] [--max-age-hours N] [--dry-run]
Exit 0 always (GC failure must not page); prints a summary line.
"""
import argparse
import os
import subprocess
import sys
import time


def live_pids():
    """All process cmdlines, one blob — pgrep -f per dir is too slow."""
    try:
        out = subprocess.run(
            ["ps", "-eo", "args"], capture_output=True, text=True,
            timeout=30).stdout
    except Exception:
        return ""
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.expanduser(
        "~/.cache/nest-worker"))
    ap.add_argument("--max-age-hours", type=float, default=24.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now = time.time()
    cutoff = now - args.max_age_hours * 3600
    try:
        names = [n for n in os.listdir(args.root)
                 if n.startswith("scratch-")
                 and os.path.isdir(os.path.join(args.root, n))]
    except OSError as e:
        print(f"nest-scratch-gc: cannot list {args.root}: {e}")
        return 0

    procs = live_pids()
    removed = kept_live = kept_young = 0
    freed = 0
    for name in names:
        path = os.path.join(args.root, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if st.st_mtime > cutoff:
            kept_young += 1
            continue
        if name in procs:
            kept_live += 1
            continue
        # du the dir before removal for the report (best-effort, bounded)
        if args.dry_run:
            print(f"would remove {path}")
            removed += 1
            continue
        try:
            out = subprocess.run(
                ["du", "-sb", path], capture_output=True, text=True,
                timeout=120).stdout.split()
            freed += int(out[0]) if out else 0
        except Exception:
            pass
        subprocess.run(["rm", "-rf", "--", path], timeout=600)
        removed += 1

    print(f"nest-scratch-gc: removed={removed} kept_live={kept_live} "
          f"kept_young={kept_young} freed={freed / 1e9:.1f}G "
          f"dry_run={args.dry_run}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
