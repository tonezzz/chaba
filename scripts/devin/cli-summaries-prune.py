#!/usr/bin/env python3
"""Prune local Devin CLI session artifacts that already live in MDDB.

Scope (housekeeping, complements session-prune.py which prunes rows in
sessions.db — this prunes the *files* those rows were distilled into):

  1. ~/.local/share/devin/cli/summaries/history_*.md — per-thread dumps.
     Every non-empty file is synced to MDDB collection
     ada-ha-bank-devin-tony (key devin/<sid>) by
     scripts/ada/sync-devin-summaries.py on the hourly
devin-summaries-sync timer, so the local copy is redundant once synced.
     A file is deleted only when ALL guards pass:
       * mtime older than --min-age-days (default 30)
       * mtime older than the session-audit marker
         (~/.local/share/devin/session-audit-marker) — the audit skill
         reads these files; never prune something not yet audited
       * the remote MDDB doc devin/<sid> exists (one /search call for
         the whole collection; MDDB unreachable => nothing is deleted)
  2. ~/.local/share/devin/cli/backups/sessions.db.* — keep newest
     --keep-backups (default 4).
  3. ~/.local/share/devin/cli/logs/devin_*.log.gz — delete older than
     --log-days (default 180).

NAMED_SUMMARIES (~/.local/share/devin/summaries) and the T2 transcript
dumps (~/.local/share/devin/transcripts) are NOT touched — the named
summaries are small and the transcripts are the keyword-recall layer.

Every deletion is appended to ~/var/chaba/reports/timeline.jsonl via
scripts/lib/report.py so the cleanup is auditable.

Usage:
  cli-summaries-prune.py [--dry-run] [--json]
                         [--min-age-days N] [--keep-backups N]
                         [--log-days N] [--no-audit-gate]
                         [--audit-marker PATH] [--no-mddb-check]
                         [--mddb URL] [--summaries-dir DIR]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from lib.report import append_timeline  # noqa: E402

HOME = Path.home()
CLI_DIR = HOME / ".local/share/devin/cli"
DEFAULT_SUMMARIES = CLI_DIR / "summaries"
DEFAULT_BACKUPS = CLI_DIR / "backups"
DEFAULT_LOGS = CLI_DIR / "logs"
DEFAULT_AUDIT_MARKER = HOME / ".local/share/devin/session-audit-marker"
COLLECTION = "ada-ha-bank-devin-tony"
NODE = "devin-cli-summaries-prune"
LAYER = "L1-producer"

_spec = importlib.util.spec_from_file_location(
    "ada_sync", REPO / "scripts/ada/sync-ada-memory-to-mddb.py")
ada_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ada_sync)


def _marker_epoch(path: Path) -> float:
    """session-audit-marker holds an ISO timestamp; mtime works too."""
    try:
        raw = path.read_text().strip()
        return datetime.fromisoformat(raw).timestamp()
    except Exception:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0


def _remote_keys(mddb_base: str) -> set[str] | None:
    """Keys present in the devin MDDB bank; None when unreachable.

    /search caps a page at 1000 docs and silently truncates a single
    limit=5000 call (the devin bank is ~2000 docs), so page with offset
    until a short page. include_content=false is passed anyway — the
    server currently returns contentMd regardless, so this is one of the
    heavier calls in the job (~tens of MB); it runs weekly, acceptable.
    """
    try:
        mddb = ada_sync.Mddb(mddb_base, timeout=120)
        keys: set[str] = set()
        offset = 0
        page_size = 1000
        while True:
            page = mddb._post("/search", {
                "collection": COLLECTION, "limit": page_size,
                "offset": offset, "include_content": False})
            docs = page if isinstance(page, list) else (
                page.get("results") or page.get("documents") or [])
            if not docs:
                break
            keys.update(d["key"] for d in docs if d.get("key"))
            offset += len(docs)
            if len(docs) < page_size:
                break
        return keys
    except Exception as exc:
        print(f"warn: mddb {COLLECTION} unreachable ({exc}) — "
              "skipping summary deletes entirely", file=sys.stderr)
        return None


def prune_summaries(args, remote_keys: set[str] | None,
                    audit_epoch: float) -> tuple[list, list]:
    """Return (deleted_paths, kept_reasons_count)."""
    deleted: list[Path] = []
    kept = {"young": 0, "unaudited": 0, "not_in_mddb": 0, "empty": 0}
    now = time.time()
    min_age_s = args.min_age_days * 86400
    for f in sorted(args.summaries_dir.glob("history_*.md")):
        try:
            st = f.stat()
        except OSError:
            continue
        if st.st_size == 0:
            kept["empty"] += 1
            continue
        age = now - st.st_mtime
        if age < min_age_s:
            kept["young"] += 1
            continue
        if not args.no_audit_gate and st.st_mtime > audit_epoch:
            kept["unaudited"] += 1
            continue
        sid = f.stem.removeprefix("history_")
        if remote_keys is not None and f"devin/{sid}" not in remote_keys:
            kept["not_in_mddb"] += 1
            continue
        if args.dry_run:
            print(f"  (dry) delete {f}")
        else:
            try:
                f.unlink()
            except OSError as exc:
                print(f"  ! {f} delete failed ({exc}) — continuing")
                continue
        deleted.append(f)
    return deleted, kept


def rotate_backups(args) -> list[Path]:
    deleted: list[Path] = []
    try:
        snaps = sorted(args.backups_dir.glob("sessions.db.*"),
                       key=lambda p: p.stat().st_mtime)
    except OSError:
        return deleted
    excess = snaps[:-args.keep_backups] if args.keep_backups > 0 else snaps
    for f in excess:
        if args.dry_run:
            print(f"  (dry) delete backup {f}")
        else:
            try:
                f.unlink()
            except OSError as exc:
                print(f"  ! {f} delete failed ({exc}) — continuing")
                continue
        deleted.append(f)
    return deleted


def prune_logs(args) -> list[Path]:
    deleted: list[Path] = []
    cutoff = time.time() - args.log_days * 86400
    try:
        logs = list(args.logs_dir.glob("devin_*.log*"))
    except OSError:
        return deleted
    for f in logs:
        try:
            if f.stat().st_mtime >= cutoff:
                continue
        except OSError:
            continue
        if args.dry_run:
            print(f"  (dry) delete log {f}")
        else:
            try:
                f.unlink()
            except OSError as exc:
                print(f"  ! {f} delete failed ({exc}) — continuing")
                continue
        deleted.append(f)
    return deleted


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-age-days", type=int, default=30,
                    help="only prune history_*.md older than this (default 30)")
    ap.add_argument("--keep-backups", type=int, default=4,
                    help="sessions.db.* snapshots to retain (default 4)")
    ap.add_argument("--log-days", type=int, default=180,
                    help="retention for devin_*.log* under cli/logs (default 180)")
    ap.add_argument("--no-audit-gate", action="store_true",
                    help="skip the session-audit-marker guard")
    ap.add_argument("--audit-marker", type=Path, default=DEFAULT_AUDIT_MARKER)
    ap.add_argument("--no-mddb-check", action="store_true",
                    help="skip the remote-doc existence guard")
    ap.add_argument("--mddb", default=ada_sync.MDDB,
                    help="MDDB base URL (default: ADA_MEMORY_MDDB_URL or "
                         "the sync script's default)")
    ap.add_argument("--summaries-dir", type=Path, default=DEFAULT_SUMMARIES)
    ap.add_argument("--backups-dir", type=Path, default=DEFAULT_BACKUPS)
    ap.add_argument("--logs-dir", type=Path, default=DEFAULT_LOGS)
    args = ap.parse_args()

    audit_epoch = _marker_epoch(args.audit_marker)
    remote_keys = None if args.no_mddb_check else _remote_keys(args.mddb)

    deleted_sum, kept = prune_summaries(args, remote_keys, audit_epoch)
    deleted_bak = rotate_backups(args)
    deleted_log = prune_logs(args)

    # Audit events only for real runs against the real dirs (same guard
    # as session-prune.py's db == DEFAULT_DB check).
    log_ok = (not args.dry_run
              and args.summaries_dir == DEFAULT_SUMMARIES)
    if log_ok:
        kind_of = lambda p: ("summary" if "summaries" in str(p)
                             else "backup" if "backups" in str(p) else "log")
        for p in deleted_sum + deleted_bak + deleted_log:
            try:
                append_timeline(NODE, LAYER, "ok",
                                f"pruned {kind_of(p)} {p.name}", ref=p)
            except Exception as exc:
                print(f"  ! timeline append failed for {p} ({exc})",
                      file=sys.stderr)
        status = "ok"
        try:
            append_timeline(
                NODE, LAYER, status,
                f"run complete: {len(deleted_sum)} summaries, "
                f"{len(deleted_bak)} backups, {len(deleted_log)} logs "
                f"deleted; kept {kept}; mddb_checked="
                f"{remote_keys is not None}")
        except Exception as exc:
            print(f"  ! timeline run-event failed ({exc})", file=sys.stderr)

    result = {
        "dry_run": args.dry_run,
        "summaries_deleted": len(deleted_sum),
        "summaries_kept": kept,
        "backups_deleted": len(deleted_bak),
        "logs_deleted": len(deleted_log),
        "audit_marker_epoch": audit_epoch,
        "mddb_checked": remote_keys is not None,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"summaries: {len(deleted_sum)} deleted "
              f"(kept: {kept})")
        print(f"backups:   {len(deleted_bak)} deleted")
        print(f"logs:      {len(deleted_log)} deleted")
        if args.dry_run:
            print("(dry-run — nothing was deleted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
