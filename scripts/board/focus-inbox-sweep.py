#!/usr/bin/env python3
"""focus-inbox-sweep — retention + dedupe for docs/ssot/focus-inbox/.

Inbox entries are transient by design (card
focus-inbox-render-handoff-flood, 2026-12-07 incident): producers file
one YAML per notice and nothing ever removed them — ~9k top-level files
had accumulated in ~10 weeks, including ~3.6k byte-identical reposts of
~100 handoff specs left by the renderer dedup bug.

Two sweeps, both top-level *.yml only (processed/, archived/ and
handoff-*.yml are other owners' namespaces — the renderer GCs its own
files, triage moves handled entries into the subdirs):

  age     — delete entries whose filename date is older than --days
            (default 30, env FOCUS_INBOX_RETENTION_DAYS). The filename
            carries the entry date; file mtime is useless in a git
            checkout (pull/clone rewrites it). Files without a leading
            ISO date are never age-swept.
  dedupe  — collapse repost duplicates: group files by the slug in
            their filename, parse only groups with >1 member, and keep
            the newest file per identical (focus.label, focus.text)
            pair. Filename grouping means steady-state runs parse ~0
            files; the first run after a repost bug pays one parse of
            the duplicate set.

kanban-commit.sh runs the age sweep every tick and the dedupe sweep
once a day (gitdir stamp); deletions ride the normal generated-paths
commit. Best-effort everywhere — a sweep failure must never wedge the
board commit.

Usage:
  focus-inbox-sweep.py [--inbox DIR] [--days N] [--dedupe] [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - repo always has pyyaml
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INBOX = REPO_ROOT / "docs" / "ssot" / "focus-inbox"
DEFAULT_DAYS = int(os.environ.get("FOCUS_INBOX_RETENTION_DAYS", "30"))

# renderer-owned namespace: handoff-<bankkey-slug>.yml files are written
# and GC'd by scripts/devin/render-handoff-inbox.py — never sweep them.
SKIP_PREFIXES = ("handoff-", "TEMPLATE")

# Filename shapes seen in the inbox:
#   2026-12-07-141856-slug.yml   board-api /inbox (YYYY-MM-DD-HHMMSS)
#   2026-10-09-0926-slug.yml     date-HHMM writers
#   2026-10-04-slug.yml          date-only writers
NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-\d{4,6})?-(?P<slug>.+)\.yml$")
HASH_SUFFIX_RE = re.compile(r"-[0-9a-f]{6}$")


def _entry_date(name: str) -> date | None:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", name)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _slug_key(name: str) -> str | None:
    """Filename slug used for dedupe grouping, or None when the name
    carries no date prefix (non-standard files are never grouped)."""
    m = NAME_RE.match(name)
    if not m:
        return None
    slug = m.group("slug")
    slug = HASH_SUFFIX_RE.sub("", slug)
    return slug or None


def _content_key(path: Path) -> str | None:
    """Identity of an inbox entry for dedupe: label + body text. None
    when the file can't be parsed — unparseable files are never
    deletion candidates."""
    if yaml is None:
        return None
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8",
                                            errors="replace")) or {}
    except Exception:
        return None
    focus = doc.get("focus") or doc
    if not isinstance(focus, dict):
        return None
    label = str(focus.get("label") or "")
    text = str(focus.get("text") or "")
    if not label and not text:
        return None
    return hashlib.sha256(f"{label}\x00{text}".encode()).hexdigest()


def _sweep_age(inbox: Path, days: int, dry: bool) -> tuple[int, int]:
    cutoff = date.today() - timedelta(days=days)
    removed = kept = 0
    for p in sorted(inbox.glob("*.yml")):
        if p.name.startswith(SKIP_PREFIXES):
            kept += 1
            continue
        d = _entry_date(p.name)
        if d is None or d >= cutoff:
            kept += 1
            continue
        if dry:
            print(f"would remove {p.name} (dated {d})")
        else:
            p.unlink()
        removed += 1
    return removed, kept


def _sweep_dedupe(inbox: Path, dry: bool) -> tuple[int, int, int]:
    """-> (removed, kept, groups_with_dups)."""
    groups: dict[str, list[Path]] = {}
    for p in sorted(inbox.glob("*.yml")):
        if p.name.startswith(SKIP_PREFIXES):
            continue
        slug = _slug_key(p.name)
        if slug:
            groups.setdefault(slug, []).append(p)

    removed = kept = dup_groups = 0
    for slug, paths in sorted(groups.items()):
        if len(paths) < 2:
            continue
        by_content: dict[str, list[Path]] = {}
        unparseable = False
        for p in paths:
            ck = _content_key(p)
            if ck is None:
                unparseable = True
                break
            by_content.setdefault(ck, []).append(p)
        if unparseable:
            kept += len(paths)
            continue
        dup_groups += 1
        for ck, members in by_content.items():
            # newest wins — filename carries the post timestamp; name
            # sort is chronological for the board-api shape and a safe
            # fallback for the others.
            members.sort(key=lambda p: p.name, reverse=True)
            keep, drop = members[0], members[1:]
            kept += 1
            for p in drop:
                if dry:
                    print(f"would dedupe {p.name} (keep {keep.name})")
                else:
                    p.unlink()
                removed += 1
    return removed, kept, dup_groups


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inbox", type=Path, default=DEFAULT_INBOX)
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS,
                    help=f"retention window for the age sweep "
                         f"(default {DEFAULT_DAYS}, env "
                         f"FOCUS_INBOX_RETENTION_DAYS)")
    ap.add_argument("--dedupe", action="store_true",
                    help="also collapse identical-content reposts")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    inbox = args.inbox
    if not inbox.is_dir():
        print(f"focus-inbox-sweep: {inbox} is not a directory",
              file=sys.stderr)
        return 1

    mode = "dry-run" if args.dry_run else "apply"
    age_removed, age_kept = _sweep_age(inbox, args.days, args.dry_run)
    print(f"focus-inbox-sweep[{mode}] age: removed {age_removed}, "
          f"kept {age_kept} (>{args.days}d)")

    if args.dedupe:
        d_removed, d_kept, groups = _sweep_dedupe(inbox, args.dry_run)
        print(f"focus-inbox-sweep[{mode}] dedupe: removed {d_removed}, "
              f"kept {d_kept} across {groups} duplicate groups")
    return 0


if __name__ == "__main__":
    sys.exit(main())
