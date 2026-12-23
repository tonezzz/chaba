#!/usr/bin/env python3
"""git-reflog-prune-missing — drop reflog entries that reference objects
missing from the object database.

Incident: card git-reflog-pruned-commits-warning-storm-idc03 (2026-12-22,
idc03 served checkout). Objects were deleted outside git's reachability
(manual object/pack cleanup during the 2026-12-18 disk-full window)
while refs/heads/master and HEAD reflogs still referenced them. Every
reflog-reading git op then printed
"warning: reflog of '...' references pruned commits" — ~32k journal
lines in ~2.3 days, ~14k/day shipped to host-logs.

Why the stock tools cannot heal this:
  - `git reflog expire --expire-unreachable` SKIPS entries whose commits
    are missing (reachability cannot be computed) — verified on git
    2.43: the dangling entry survives.
  - `git reflog expire --expire=now --all` removes them but destroys the
    entire recovery reflog — the disclosed tradeoff of the interim fix.
  - `git prune`/`git gc`/`git repack -ad` all preserve reflog-referenced
    objects, so they can never create OR clean this state.

This script drops ONLY the dangling entries: every other reflog line is
preserved byte-for-byte, so the recovery window is untouched.

Reflog line format: ``<old-sha> <new-sha> <ident> <epoch> <tz>\\t<msg>``.
An entry is dropped when its new-sha (the commit the entry points at)
or its non-zero old-sha is absent from the ODB.

Usage: git-reflog-prune-missing.py [--check] [repo-dir]
  --check   report dangling entries per reflog file, change nothing.
Exit: 0 always (hygiene step — never fails the caller's pull).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ZERO = {"0" * n for n in (40, 64)}


def _git(repo: str, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, text=True, timeout=120,
    ).stdout.strip()


def _is_sha(tok: str) -> bool:
    return len(tok) in (40, 64) and all(c in "0123456789abcdef" for c in tok)


def _reflog_files(repo: str) -> list[str]:
    """All reflog files visible to this checkout: own worktree HEAD log,
    common refs logs, and every linked worktree's HEAD log."""
    gitdir = _git(repo, "rev-parse", "--path-format=absolute",
                  "--git-dir") or _git(repo, "rev-parse", "--git-dir")
    common = _git(repo, "rev-parse", "--path-format=absolute",
                  "--git-common-dir") or gitdir
    dirs = []
    for d in (os.path.join(gitdir, "logs"),
              os.path.join(common, "logs")):
        if os.path.isdir(d):
            dirs.append(os.path.realpath(d))
    wtglob = os.path.join(common, "worktrees")
    if os.path.isdir(wtglob):
        for name in os.listdir(wtglob):
            d = os.path.realpath(os.path.join(wtglob, name, "logs"))
            if os.path.isdir(d):
                dirs.append(d)
    seen, files = set(), []
    for d in dirs:
        if d in seen:
            continue
        seen.add(d)
        for root, _dirs, names in os.walk(d):
            for n in names:
                p = os.path.join(root, n)
                if os.path.isfile(p):
                    files.append(p)
    return files


def _missing_objects(repo: str, files: list[str]) -> tuple[set[str], int]:
    """Return (missing-sha set, total reflog lines scanned)."""
    shas: set[str] = set()
    total = 0
    for path in files:
        try:
            with open(path, "r", errors="replace") as fh:
                for line in fh:
                    total += 1
                    parts = line.split(None, 2)
                    if len(parts) < 2:
                        continue
                    for tok in parts[:2]:
                        if _is_sha(tok) and tok not in ZERO:
                            shas.add(tok)
        except OSError:
            continue
    if not shas:
        return set(), total
    missing: set[str] = set()
    proc = subprocess.run(
        ["git", "-C", repo, "cat-file", "--batch-check"],
        input="\n".join(sorted(shas)), capture_output=True, text=True,
        timeout=300,
    )
    for out in proc.stdout.splitlines():
        # "<sha> missing" vs "<sha> <type> <size>"
        bits = out.split()
        if len(bits) >= 2 and bits[1] == "missing":
            missing.add(bits[0])
    return missing, total


def _heal_file(path: str, missing: set[str], check_only: bool) -> int:
    """Rewrite one reflog file without dangling entries. Returns drops."""
    try:
        with open(path, "r", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return 0
    kept, drops = [], 0
    for line in lines:
        parts = line.split(None, 2)
        bad = False
        if len(parts) >= 2:
            new = parts[1]
            old = parts[0]
            if _is_sha(new) and new in missing:
                bad = True
            elif _is_sha(old) and old not in ZERO and old in missing:
                bad = True
        if bad:
            drops += 1
        else:
            kept.append(line)
    if drops and not check_only:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                                   prefix=".reflog-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.writelines(kept)
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return drops


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--check"]
    check_only = "--check" in sys.argv[1:]
    repo = args[0] if args else os.getcwd()
    if not _git(repo, "rev-parse", "--is-inside-work-tree"):
        return 0
    files = _reflog_files(repo)
    if not files:
        return 0
    missing, _total = _missing_objects(repo, files)
    if not missing:
        return 0
    total_drops = 0
    per_file = []
    for path in files:
        n = _heal_file(path, missing, check_only)
        if n:
            total_drops += n
            per_file.append(f"{path}: {n}")
    mode = "check" if check_only else "healed"
    print(f"git-reflog-prune-missing: {mode} {total_drops} dangling "
          f"reflog entries ({len(missing)} missing objects) "
          f"in {repo}: {'; '.join(per_file[:8])}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # hygiene must never break the caller
        print(f"git-reflog-prune-missing: skipped ({exc})", file=sys.stderr)
        sys.exit(0)
