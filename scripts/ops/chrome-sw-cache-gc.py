#!/usr/bin/env python3
"""chrome-sw-cache-gc.py — bounded GC for Chromium Service Worker
CacheStorage (card ha-pwa-workbox-cache-cap / HOM-2012).

2026-12-06 tony-dell disk emergency: the Chrome Default profile's
CacheStorage for origin tony-ha.surf-thailand.com grew to ~21G in a
single workbox file-cache bucket (upstream HA frontend bug — the
catch-all file-cache route has maxAgeSeconds but no maxEntries and
caches cross-origin responses; tracked on card
ha-frontend-sw-file-cache-crossorigin). Manual delete recovered the
disk; without a bound it regrows.

disk-remediate.yml already has a Chrome SW sweep, but it is reactive —
it only runs when a human/agent invokes the playbook with
-disk_remediate_apply=true during disk pressure. This job is the
proactive half: a scheduled sweep that keeps total CacheStorage under
a cap on hosts that browse the HA PWA.

Discovery: any "<browser-config>/<profile>/Service Worker/CacheStorage"
under ~/.config (covers google-chrome, chromium, google-chrome-debug,
microsoft-edge, brave, vivaldi, ...) and ~/Library/Application Support
(macOS Chrome/Edge/Brave). The path itself is the signature — non-browser
config dirs never contain it.

Policy (all rebuildable cache — a miss just refetches):

  total <= CAP_GIB                      -> report only, exit 0
  total >  CAP_GIB                      -> phase 1: delete files older
                                           than AGE_DAYS; phase 2: if
                                           still over cap, delete oldest
                                           files first until under cap.

Guards:
  * only regular files directly under a discovered CacheStorage root;
    symlinks and anything resolving outside the root are skipped
  * leveldb index dirs ("index", "index-dir") are never deleted — a
    missing blob is a cache miss, a missing index is corruption
  * files younger than MIN_AGE_H are never deleted (phase 2 included) —
    protects blobs mid-write; a persistently-hot cache reports
    over-cap-residual instead of thrashing

Writes reports/chrome-sw-cache-gc/{latest.json,stats.jsonl} under the
repo (reports/ is gitignored — local artifacts). --dry-run reports only.

Usage: chrome-sw-cache-gc.py [--dry-run] [--config-root DIR]
       [--support-root DIR] [--cap-gib N] [--age-days N]
Env:   CHROME_SW_CAP_GIB (5 — matches disk-remediate disk_chrome_sw_cap_gib)
       CHROME_SW_AGE_DAYS (7 — matches disk_chrome_cache_age_days)
       CHROME_SW_MIN_AGE_H (1)
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPORT_DIR = Path(os.environ.get(
    "CHROME_SW_GC_REPORT_DIR",
    str(REPO / "reports" / "chrome-sw-cache-gc")))
CAP_GIB = float(os.environ.get("CHROME_SW_CAP_GIB", "5"))
AGE_S = int(float(os.environ.get("CHROME_SW_AGE_DAYS", "7")) * 86400)
MIN_AGE_S = int(float(os.environ.get("CHROME_SW_MIN_AGE_H", "1")) * 3600)
INDEX_NAMES = {"index", "index-dir"}


def dt_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def discover_roots(config_root: Path, support_root: Path):
    """Yield CacheStorage dirs matching
    <config>/<browser>[/<vendor>]/<profile>/Service Worker/CacheStorage.

    Two profile depths cover both flat layouts (google-chrome/Default,
    chromium/Profile 1) and vendor-nested ones (BraveSoftware/
    Brave-Browser/Default). The literal "Service Worker/CacheStorage"
    suffix is the signature — non-browser config dirs never contain it.
    """
    def sw_dir(parent: Path):
        sw = parent / "Service Worker" / "CacheStorage"
        return sw if sw.is_dir() and not sw.is_symlink() else None

    def children(d: Path):
        try:
            return [p for p in sorted(d.iterdir())
                    if p.is_dir() and not p.is_symlink()]
        except OSError:
            return []

    for base in (config_root, support_root):
        if not base.is_dir():
            continue
        for browser in children(base):
            for prof in children(browser):
                hit = sw_dir(prof)
                if hit:
                    yield hit
                # vendor-nested: <browser>/<product>/<profile>
                for sub in children(prof):
                    hit = sw_dir(sub)
                    if hit:
                        yield hit


def scan(root: Path):
    """-> (files, total_bytes). files = [(mtime, size, path)]."""
    files = []
    total = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # prune index leveldb dirs and symlinked dirs up front
        dirnames[:] = [d for d in dirnames
                       if d not in INDEX_NAMES
                       and not os.path.islink(os.path.join(dirpath, d))]
        for name in filenames:
            if name in INDEX_NAMES:
                continue  # leveldb index file — never a deletion candidate
            fp = Path(dirpath) / name
            try:
                st = os.lstat(fp)
            except OSError:
                continue
            if not os.path.isfile(fp) or os.path.islink(fp):
                continue
            # defense in depth: resolved path must stay under root
            try:
                rp = fp.resolve()
                rp.relative_to(root)
            except (OSError, ValueError):
                continue
            files.append((st.st_mtime, st.st_size, fp))
            total += st.st_size
    files.sort(key=lambda t: t[0])
    return files, total


def origin_of(root: Path, fp: Path) -> str:
    """CacheStorage/<origin-hash>/<cache>/... -> origin-hash (level 1)."""
    try:
        rel = fp.relative_to(root)
    except ValueError:
        return "?"
    return rel.parts[0] if rel.parts else "?"


def delete_file(fp: Path) -> bool:
    try:
        fp.unlink()
        return True
    except OSError:
        return False


def prune_empty_dirs(root: Path):
    """Remove now-empty dirs bottom-up, never above root."""
    removed = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=False,
                                              followlinks=False):
        dp = Path(dirpath)
        if dp == root:
            continue
        try:
            if not any(dp.iterdir()):
                dp.rmdir()
                removed += 1
        except OSError:
            pass
    return removed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--config-root",
                    default=str(Path.home() / ".config"))
    ap.add_argument("--support-root",
                    default=str(Path.home() / "Library"
                                / "Application Support"))
    ap.add_argument("--cap-gib", type=float, default=CAP_GIB)
    ap.add_argument("--age-days", type=float, default=AGE_S / 86400)
    ap.add_argument("--min-age-h", type=float, default=MIN_AGE_S / 3600)
    args = ap.parse_args()

    config_root = Path(args.config_root).expanduser()
    support_root = Path(args.support_root).expanduser()
    cap_bytes = args.cap_gib * 1024 ** 3
    age_s = args.age_days * 86400
    min_age_s = args.min_age_h * 3600
    now = time.time()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    roots = list(discover_roots(config_root, support_root))
    if not roots:
        print("chrome-sw-cache-gc: no CacheStorage roots found — nothing "
              "to do")
        report = {"ts": dt_now(), "status": "absent", "roots": [],
                  "totals": {}}
        (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
        return 0

    all_files = []          # (mtime, size, path, root)
    per_root = []
    for root in roots:
        files, total = scan(root)
        per_root.append({"root": str(root), "bytes": total,
                         "files": len(files)})
        for mt, sz, fp in files:
            all_files.append((mt, sz, fp, root))
    all_files.sort(key=lambda t: t[0])

    total_bytes = sum(t[1] for t in all_files)
    gib = 1024 ** 3
    print(f"chrome-sw-cache-gc {'DRY-RUN ' if args.dry_run else ''}"
          f"cap={args.cap_gib}GiB age>{args.age_days}d")
    print(f"  roots={len(roots)} files={len(all_files)} "
          f"total={total_bytes / gib:.2f}GiB")

    totals = {"deleted": 0, "would_delete": 0, "failed": 0,
              "bytes_freed": 0, "bytes_would_free": 0,
              "phase1_age": 0, "phase2_size": 0,
              "skipped_young": 0, "dirs_removed": 0}
    per_origin = {}
    if total_bytes <= cap_bytes:
        status = "under-cap"
    else:
        status = "swept" if not args.dry_run else "would-sweep"

    if total_bytes > cap_bytes:
        remaining = total_bytes
        deleted_paths = set()

        def maybe_delete(mt, sz, fp, phase):
            nonlocal remaining
            if args.dry_run:
                totals["would_delete"] += 1
                totals["bytes_would_free"] += sz
                totals[f"phase{phase}_{'age' if phase == 1 else 'size'}"] += 1
                deleted_paths.add(fp)
                remaining -= sz  # simulate so phase 2 stops at the cap
                return
            if delete_file(fp):
                totals["deleted"] += 1
                totals["bytes_freed"] += sz
                totals[f"phase{phase}_{'age' if phase == 1 else 'size'}"] += 1
                deleted_paths.add(fp)
                remaining -= sz
            else:
                totals["failed"] += 1

        # phase 1: age-based — mirrors disk-remediate (>7d entries)
        for mt, sz, fp, root in all_files:
            if mt < now - age_s and now - mt >= min_age_s:
                maybe_delete(mt, sz, fp, 1)

        # phase 2: still over cap -> oldest-first until under cap
        if remaining > cap_bytes:
            for mt, sz, fp, root in all_files:
                if remaining <= cap_bytes:
                    break
                if fp in deleted_paths:
                    continue
                if now - mt < min_age_s:
                    totals["skipped_young"] += 1
                    continue
                maybe_delete(mt, sz, fp, 2)
            if remaining > cap_bytes:
                status += "-residual"  # everything left is younger than
                # MIN_AGE_H — genuinely hot cache; next run re-checks

        if not args.dry_run:
            for root in roots:
                totals["dirs_removed"] += prune_empty_dirs(root)

    # per-origin breakdown for the report (post-sweep view on dry numbers
    # is approximate — sizes of deleted files still counted; fine for triage)
    for mt, sz, fp, root in all_files:
        per_origin[origin_of(root, fp)] = \
            per_origin.get(origin_of(root, fp), 0) + sz
    top_origins = sorted(per_origin.items(), key=lambda kv: -kv[1])[:10]

    report = {
        "ts": dt_now(), "status": status, "dry_run": args.dry_run,
        "cap_gib": args.cap_gib, "age_days": args.age_days,
        "min_age_h": args.min_age_h,
        "roots": per_root,
        "total_bytes": total_bytes,
        "top_origins": [{"origin_dir": k, "bytes": v}
                        for k, v in top_origins],
        "totals": totals,
    }
    (REPORT_DIR / "latest.json").write_text(json.dumps(report, indent=2))
    with open(REPORT_DIR / "stats.jsonl", "a") as f:
        f.write(json.dumps({"ts": report["ts"], "status": status,
                            "dry_run": args.dry_run,
                            "total_gib": round(total_bytes / gib, 2),
                            **{k: v for k, v in totals.items()
                               if k.startswith(("deleted",
                                                "bytes_freed"))}}) + "\n")

    print(f"  status={status} deleted={totals['deleted']} "
          f"would={totals['would_delete']} failed={totals['failed']} "
          f"freed={totals['bytes_freed'] / gib:.2f}GiB "
          f"would_free={totals['bytes_would_free'] / gib:.2f}GiB "
          f"dirs_removed={totals['dirs_removed']}")
    for k, v in top_origins[:5]:
        print(f"    origin {k}: {v / gib:.2f}GiB")
    return 0 if totals["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
