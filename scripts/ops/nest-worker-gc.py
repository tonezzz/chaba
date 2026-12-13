#!/usr/bin/env python3
"""nest-worker-gc.py — TTL garbage collector for ~/.cache/nest-worker
(OPS-1805 / card nest-worker-cache-ttl-policy).

nest-worker job workspaces accumulate forever: every timed-out classify.py
album leaks a ~13G scratch dir (OPS-1905 root cause — see
nest-classify-scratch-leak), and completed job dirs (bench models, HF
prestages, takeout staging) are never reaped. Observed 2026-12-06:
con01 122G, idc02 72G, tony-dell 41G+ — three hosts, same disease.

Two TTL tiers, both gated on "no live process holds the dir":

  scratch tier  (scratch-*, cls-*)
      whole workdirs AND leaked cls-* album dirs nested one level
      inside them — TTL_SCRATCH_H (default 24h). Scratch is disposable
      by definition; results live elsewhere.

  workspace tier  (everything else: img-gen-bench, devnest-*-prestage,
      takeout-*, ...)
      completed job workspaces — TTL_JOB_D (default 14d, per card
      recommendation: jobs rarely re-read old workspaces).

"Live" = any /proc/*/cmdline contains the candidate path (covers
classify.py --workdir, nest-mgr children, shells cd'd inside). A second
structural guard: newest-mtime-anywhere-in-tree must exceed the TTL —
an active job keeps its dirs fresh even between process spawns.

Writes reports/nest-worker-gc/{latest.json,stats.jsonl} under the repo
(reports/ is gitignored — local artifacts). Deletion uses shutil.rmtree
with a symlink-safe guard (never follows links, refuses paths outside
ROOT). --dry-run reports only.

Usage: nest-worker-gc.py [--dry-run] [--root PATH]
Env:   NEST_GC_ROOT          (default ~/.cache/nest-worker)
       NEST_GC_SCRATCH_H     (default 24)
       NEST_GC_JOB_D         (default 14)
       NEST_GC_MAX_SCAN      (default 200000 dir entries per candidate)
"""

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPORT_DIR = Path(os.environ.get(
    "NEST_GC_REPORT_DIR",
    str(REPO / "reports" / "nest-worker-gc")))
ROOT = Path(os.environ.get(
    "NEST_GC_ROOT",
    str(Path.home() / ".cache" / "nest-worker"))).resolve()
SCRATCH_TTL_S = int(os.environ.get("NEST_GC_SCRATCH_H", "24")) * 3600
JOB_TTL_S = int(os.environ.get("NEST_GC_JOB_D", "14")) * 86400
MAX_SCAN = int(os.environ.get("NEST_GC_MAX_SCAN", "200000"))
SCRATCH_PREFIXES = ("scratch-", "cls-")


def dt_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def proc_cmdlines():
    """All process cmdlines as bytes, one shot — /proc scan is cheap."""
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                out.append(f.read())
        except OSError:
            continue
    return out


def is_live(path: Path, cmdlines) -> bool:
    """True if any process cmdline references this dir path."""
    needle = os.fsencode(str(path))
    return any(needle in cl for cl in cmdlines)


def orphaned_procs(root: Path):
    """Pids whose cwd is a deleted dir under root — pack-run orphans
    (OPS-2077: subprocess timeout killed only the `sh -c` wrapper,
    classify.py reparented to systemd --user with a deleted cwd). Their
    cmdlines still hold the live-gate, so they are reported separately:
    the nest-worker reaper is what actually kills them; GC only needs
    to see them."""
    root_b = os.fsencode(str(root))
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            continue
        if cwd.endswith(" (deleted)"):
            base = os.fsencode(cwd[:-len(" (deleted)")])
            if base == root_b or base.startswith(root_b + b"/"):
                out.append(int(pid))
    return out


def newest_mtime(path: Path, budget: int):
    """Max mtime anywhere under path (files+dirs), bounded by budget.
    Returns (mtime, scanned, truncated)."""
    newest = path.stat().st_mtime
    scanned = 0
    truncated = False
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in dirnames + filenames:
            scanned += 1
            if scanned > budget:
                truncated = True
                return newest, scanned, truncated
            try:
                mt = os.lstat(os.path.join(dirpath, name)).st_mtime
            except OSError:
                continue
            if mt > newest:
                newest = mt
    return newest, scanned, truncated


def dir_size(path: Path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                continue
    return total


def safe_delete(path: Path, root: Path):
    """rmtree with guards: resolved path must stay under root."""
    rp = path.resolve()
    if rp == root or root not in rp.parents:
        return False, "outside-root"
    try:
        shutil.rmtree(rp)
        return True, "deleted"
    except OSError as e:
        return False, f"rm-failed: {e}"


def candidates(root: Path):
    """Yield (path, tier, ttl_s). Tier 'scratch' gets nested cls-* scan."""
    if not root.is_dir():
        return
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        if entry.name.startswith(SCRATCH_PREFIXES):
            yield entry, "scratch", SCRATCH_TTL_S
            # leaked album extractions nested inside the workdir
            try:
                subs = sorted(entry.iterdir())
            except OSError:
                continue
            for sub in subs:
                if (sub.is_dir() and not sub.is_symlink()
                        and sub.name.startswith("cls-")):
                    yield sub, "scratch", SCRATCH_TTL_S
        else:
            yield entry, "workspace", JOB_TTL_S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    root = Path(args.root).resolve()

    now = time.time()
    cmdlines = proc_cmdlines()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    results = []
    totals = {"deleted": 0, "would_delete": 0, "skipped_live": 0,
              "skipped_fresh": 0, "failed": 0, "bytes_freed": 0,
              "bytes_would_free": 0}

    if not root.is_dir():
        print(f"nest-worker-gc: {root} absent — nothing to do")
        report = {"ts": dt_now(), "root": str(root), "status": "absent",
                  "totals": totals, "entries": []}
        (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
        return 0

    for path, tier, ttl in candidates(root):
        rec = {"path": str(path), "tier": tier, "ttl_s": ttl}
        if is_live(path, cmdlines):
            rec["action"] = "skip-live"
            totals["skipped_live"] += 1
            results.append(rec)
            continue
        newest, scanned, truncated = newest_mtime(path, MAX_SCAN)
        age = now - newest
        rec.update({"age_h": round(age / 3600, 1),
                    "newest_mtime": datetime.fromtimestamp(
                        newest, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "scanned": scanned, "scan_truncated": truncated})
        if age < ttl:
            rec["action"] = "skip-fresh"
            totals["skipped_fresh"] += 1
            results.append(rec)
            continue
        size = dir_size(path)
        rec["bytes"] = size
        if args.dry_run:
            rec["action"] = "would-delete"
            totals["would_delete"] += 1
            totals["bytes_would_free"] += size
        else:
            ok, why = safe_delete(path, root)
            rec["action"] = "delete" if ok else "failed"
            rec["result"] = why
            if ok:
                totals["deleted"] += 1
                totals["bytes_freed"] += size
            else:
                totals["failed"] += 1
        results.append(rec)

    report = {"ts": dt_now(), "root": str(root), "dry_run": args.dry_run,
              "ttl_scratch_h": SCRATCH_TTL_S / 3600,
              "ttl_job_d": JOB_TTL_S / 86400,
              "orphaned_procs": orphaned_procs(root),
              "totals": totals, "entries": results}
    (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
    with open(REPORT_DIR / "stats.jsonl", "a") as f:
        f.write(json.dumps({"ts": report["ts"], "dry_run": args.dry_run,
                            **totals}) + "\n")

    gib = 1024 ** 3
    print(f"nest-worker-gc {'DRY-RUN ' if args.dry_run else ''}{root}")
    print(f"  deleted={totals['deleted']} would={totals['would_delete']} "
          f"live={totals['skipped_live']} fresh={totals['skipped_fresh']} "
          f"failed={totals['failed']}")
    print(f"  freed={totals['bytes_freed'] / gib:.1f}GiB "
          f"would_free={totals['bytes_would_free'] / gib:.1f}GiB")
    for rec in results:
        if rec["action"] in ("delete", "would-delete", "failed"):
            print(f"  {rec['action']:13} {rec.get('bytes', 0) / gib:7.1f}GiB "
                  f"{rec['path']} (age {rec.get('age_h', 0):.0f}h)")
    return 0 if totals["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
