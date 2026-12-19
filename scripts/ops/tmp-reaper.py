#!/usr/bin/env python3
"""tmp-reaper.py — garbage collector for /tmp job scratch on tmpfs hosts
(card tony-dell-tmp-pressure / OPS-2344, 2026-12-14).

/tmp on tony-dell is a 7.5G tmpfs that hit 80% (6.0G) and started
failing jobs (adobe-stock-reindex-sync 'Disk quota exceeded' on
reindex.json). systemd-tmpfiles-clean only reaps at 10d — far too slow
for tmpfs churn. This reaper runs 6-hourly and deletes idle job
scratch much sooner.

Two candidate tiers, both gated on "no live process holds the path"
(cmdline + cwd + open-fd scan of /proc — covers --disk-cache-dir
flags, pytest tmp_path, devin overflow files that never appear in
cmdlines):

  pattern tier  (JOB_PATTERNS + children of CONTAINER_GLOBS)
      known job-scratch namespaces: dispatch-merge-*, dispatch-wt-*,
      devin-task-*, takeout-x-*, pytest-*, chaba-*, bnb[0-9]*, tmp.*
      (mktemp -d), opencode* (opencode CLI scratch — 1.2G stale dir
      contributed to the 2026-12-18 idc03 /tmp 100% incident),
      merge-sweep-* (85 leaked workdirs ~35G same incident), and
      shell-* children of devin-overflows-* — TTL_PATTERN_H
      (default 24h).

  generic tier  (every other top-level entry not whitelisted)
      one-off scratch files/dirs (pc-tree, *.zip, *.log, installer
      dirs) — TTL_GENERIC_D (default 7d, still ahead of tmpfiles' 10d).

Pressure escalation: when the filesystem holding ROOT is more than
TMP_REAPER_PRESSURE_PCT% full (default 60), pattern TTL drops to
TMP_REAPER_PRESSURE_PATTERN_H (default 6h) and generic TTL to
TMP_REAPER_PRESSURE_GENERIC_D (default 2d). Bounds tmpfs occupancy
even when a single job dumps gigabytes between runs.

"Live" = /proc cmdline token, cwd, or open fd references the path or a
descendant. Second guard: newest-mtime-anywhere-in-tree must exceed
the TTL — an active job keeps its dirs fresh even between spawns.

Never touches: dot-entries, PROTECTED_PREFIXES (systemd-private-*,
snap.*, snap-private-tmp — snapd's root-owned private /tmp, ssh-*,
tmux-, X11/pulse/fontconfig sockets, hsperfdata), or
symlinks. Deletion uses shutil.rmtree/unlink with a path guard
(resolved path must stay under ROOT).

Writes reports/tmp-reaper/{latest.json,stats.jsonl} under the repo
(reports/ is gitignored — local artifacts). --dry-run reports only.

Usage: tmp-reaper.py [--dry-run] [--root PATH]
Env:   TMP_REAPER_ROOT                (default /tmp)
       TMP_REAPER_PATTERN_H           (default 24)
       TMP_REAPER_GENERIC_D           (default 7)
       TMP_REAPER_PRESSURE_PCT        (default 60)
       TMP_REAPER_PRESSURE_PATTERN_H  (default 6)
       TMP_REAPER_PRESSURE_GENERIC_D  (default 2)
       TMP_REAPER_MAX_SCAN            (default 200000 entries/candidate)
       TMP_REAPER_REPORT_DIR          (default <repo>/reports/tmp-reaper)
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    REPO = Path(__file__).resolve().parents[2]
except IndexError:
    REPO = Path.home()
REPORT_DIR = Path(os.environ.get(
    "TMP_REAPER_REPORT_DIR",
    str(REPO / "reports" / "tmp-reaper")))
ROOT = Path(os.environ.get("TMP_REAPER_ROOT", "/tmp")).resolve()
PATTERN_TTL_S = int(os.environ.get("TMP_REAPER_PATTERN_H", "24")) * 3600
GENERIC_TTL_S = int(os.environ.get("TMP_REAPER_GENERIC_D", "7")) * 86400
PRESSURE_PCT = float(os.environ.get("TMP_REAPER_PRESSURE_PCT", "60"))
PRESSURE_PATTERN_TTL_S = int(
    os.environ.get("TMP_REAPER_PRESSURE_PATTERN_H", "6")) * 3600
PRESSURE_GENERIC_TTL_S = int(
    os.environ.get("TMP_REAPER_PRESSURE_GENERIC_D", "2")) * 86400
MAX_SCAN = int(os.environ.get("TMP_REAPER_MAX_SCAN", "200000"))

JOB_PATTERNS = (
    "dispatch-merge-*", "dispatch-wt-*", "devin-task-*",
    "merge-sweep-*",
    "takeout-x-*", "pytest-of-*", "pytest-*",
    "chaba-*", "bnb[0-9]*", "tmp.*", "opencode*",
)
# Top-level dirs whose CHILDREN are job scratch even when the child
# name itself doesn't match JOB_PATTERNS (devin CLI overflow dirs hold
# thousands of shell-* dirs that accumulate forever).
CONTAINER_GLOBS = ("devin-overflows-*",)

PROTECTED_PREFIXES = (
    "systemd-private-", "systemd-", "snap.", "snap-private-tmp",
    "ssh-", "tmux-",
    ".X11-unix", ".ICE-unix", ".Test-unix", ".font-unix", ".XIM-unix",
    ".org.chromium", ".com.google", ".dbus", "at-spi", "pulse-",
    "pipewire", "dconf", "gnupg", "keyring", "baloo", "ksycoca",
    "fontconfig", "gcc-", "cc-", "g++", "hsperfdata_",
)

# Trailing chars that commonly glue onto /tmp paths inside cmdline
# tokens (--dir=/tmp/x,), quotes) — stripped so refs match real names.
_TOKEN_STRIP = "\"'`,;:!?)]}>"
# cmdline args are NUL-separated — [^\x00]+ keeps spaces inside a
# single arg (a spaced /tmp path still refs correctly); rstrip in add()
# trims trailing punctuation that glues onto tokens (--dir=/tmp/x,).
_CMDLINE_TMP_RE = re.compile(rb"/tmp/[^\x00]+")


def dt_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tmp_refs(root: Path):
    """Relative /tmp paths referenced by any process: cmdline tokens,
    cwds, and open fds. One-shot /proc scan."""
    refs = set()
    root_s = str(root)

    def add(path: str):
        path = path.rstrip(_TOKEN_STRIP)
        if path == root_s:
            return
        if path.startswith(root_s + "/"):
            refs.add(path[len(root_s) + 1:])

    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        pdir = f"/proc/{pid}"
        try:
            with open(f"{pdir}/cmdline", "rb") as f:
                cl = f.read()
        except OSError:
            cl = b""
        for m in _CMDLINE_TMP_RE.finditer(cl):
            try:
                add(os.fsdecode(m.group(0)))
            except UnicodeDecodeError:
                continue
        try:
            cwd = os.readlink(f"{pdir}/cwd")
        except OSError:
            cwd = ""
        if cwd.endswith(" (deleted)"):
            cwd = cwd[:-len(" (deleted)")]
        if cwd:
            add(cwd)
        try:
            fds = os.listdir(f"{pdir}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                tgt = os.readlink(f"{pdir}/fd/{fd}")
            except OSError:
                continue
            if tgt == root_s or tgt.startswith(root_s + "/"):
                add(tgt)
    return refs


def build_live_checker(refs):
    """refs_by_top: top-level component -> list of deeper rel paths.
    A candidate is live if any ref equals it or lives beneath it."""
    by_top = {}
    for r in refs:
        top = r.split("/", 1)[0]
        by_top.setdefault(top, []).append(r)

    def is_live(rel: str) -> bool:
        top = rel.split("/", 1)[0]
        for r in by_top.get(top, ()):
            if r == rel or r.startswith(rel + "/"):
                return True
        return False
    return is_live


def newest_mtime(path: Path, budget: int):
    """Max mtime anywhere under path (files+dirs), bounded by budget.
    Returns (mtime, scanned, truncated)."""
    try:
        newest = path.stat().st_mtime
    except OSError:
        return 0, 0, False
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


def path_size(path: Path):
    try:
        if path.is_dir() and not path.is_symlink():
            total = 0
            for dirpath, _dirnames, filenames in os.walk(
                    path, followlinks=False):
                for name in filenames:
                    try:
                        total += os.lstat(
                            os.path.join(dirpath, name)).st_size
                    except OSError:
                        continue
            return total
        return path.lstat().st_size
    except OSError:
        return 0


def safe_delete(path: Path, root: Path):
    """Delete file or tree with guards: resolved path must stay under
    root; never follows symlinks (callers skip them anyway)."""
    rp = path.resolve()
    if rp == root or root not in rp.parents:
        return False, "outside-root"
    try:
        if rp.is_dir() and not rp.is_symlink():
            shutil.rmtree(rp)
        else:
            rp.unlink()
        return True, "deleted"
    except FileNotFoundError:
        # vanished between iterdir() and delete (concurrent job scratch
        # is created/removed constantly) — the goal state already holds
        return True, "already-gone"
    except OSError as e:
        return False, f"rm-failed: {e}"


def tier_of(name: str):
    if any(fnmatch.fnmatchcase(name, p) for p in JOB_PATTERNS):
        return "pattern"
    if any(name.startswith(p) for p in PROTECTED_PREFIXES):
        return None
    if name.startswith("."):
        return None
    return "generic"


def candidates(root: Path):
    """Yield (path, tier, rel)."""
    if not root.is_dir():
        return
    for entry in sorted(root.iterdir()):
        if entry.is_symlink():
            continue
        tier = tier_of(entry.name)
        if tier:
            yield entry, tier, entry.name
        # children of scratch-container dirs are pattern-tier even
        # when their own names don't match JOB_PATTERNS
        if entry.is_dir() and any(
                fnmatch.fnmatchcase(entry.name, g)
                for g in CONTAINER_GLOBS):
            try:
                subs = sorted(entry.iterdir())
            except OSError:
                continue
            for sub in subs:
                if sub.is_symlink():
                    continue
                yield sub, "pattern", f"{entry.name}/{sub.name}"


def orphaned_procs(root: Path):
    """Pids whose cwd is a deleted dir under root (same convention as
    nest-worker-gc — reported, not killed)."""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    root = Path(args.root).resolve()

    now = time.time()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    totals = {"deleted": 0, "would_delete": 0, "skipped_live": 0,
              "skipped_fresh": 0, "failed": 0, "bytes_freed": 0,
              "bytes_would_free": 0}

    usage = shutil.disk_usage(root)
    used_pct = 100.0 * usage.used / usage.total if usage.total else 0.0
    pressure = used_pct > PRESSURE_PCT
    pattern_ttl = (PRESSURE_PATTERN_TTL_S if pressure
                   else PATTERN_TTL_S)
    generic_ttl = (PRESSURE_GENERIC_TTL_S if pressure
                   else GENERIC_TTL_S)

    refs = tmp_refs(root)
    is_live = build_live_checker(refs)

    results = []
    if not root.is_dir():
        print(f"tmp-reaper: {root} absent — nothing to do")
        report = {"ts": dt_now(), "root": str(root), "status": "absent",
                  "totals": totals, "entries": []}
        (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
        return 0

    for path, tier, rel in candidates(root):
        ttl = pattern_ttl if tier == "pattern" else generic_ttl
        rec = {"path": str(path), "tier": tier, "rel": rel,
               "ttl_s": ttl}
        if is_live(rel):
            rec["action"] = "skip-live"
            totals["skipped_live"] += 1
            results.append(rec)
            continue
        newest, scanned, truncated = newest_mtime(path, MAX_SCAN)
        age = now - newest
        rec.update({"age_h": round(age / 3600, 1),
                    "newest_mtime": datetime.fromtimestamp(
                        newest, timezone.utc).strftime(
                            "%Y-%m-%dT%H:%M:%SZ") if newest else None,
                    "scanned": scanned, "scan_truncated": truncated})
        if age < ttl:
            rec["action"] = "skip-fresh"
            totals["skipped_fresh"] += 1
            results.append(rec)
            continue
        size = path_size(path)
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
              "fs_used_pct": round(used_pct, 1),
              "pressure": pressure,
              "ttl_pattern_h": pattern_ttl / 3600,
              "ttl_generic_d": generic_ttl / 86400,
              "orphaned_procs": orphaned_procs(root),
              "totals": totals, "entries": results}
    (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
    with open(REPORT_DIR / "stats.jsonl", "a") as f:
        f.write(json.dumps({"ts": report["ts"], "dry_run": args.dry_run,
                            "fs_used_pct": report["fs_used_pct"],
                            "pressure": pressure, **totals}) + "\n")

    gib = 1024 ** 3
    print(f"tmp-reaper {'DRY-RUN ' if args.dry_run else ''}{root} "
          f"({used_pct:.0f}% used"
          f"{', PRESSURE' if pressure else ''})")
    print(f"  deleted={totals['deleted']} would={totals['would_delete']} "
          f"live={totals['skipped_live']} "
          f"fresh={totals['skipped_fresh']} failed={totals['failed']}")
    print(f"  freed={totals['bytes_freed'] / gib:.1f}GiB "
          f"would_free={totals['bytes_would_free'] / gib:.1f}GiB")
    for rec in results:
        if rec["action"] in ("delete", "would-delete", "failed"):
            print(f"  {rec['action']:13} "
                  f"{rec.get('bytes', 0) / gib:7.1f}GiB "
                  f"{rec['path']} (age {rec.get('age_h', 0):.0f}h)")
    return 0 if totals["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
