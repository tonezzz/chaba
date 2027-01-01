#!/usr/bin/env python3
"""session-hygiene-audit.py — detect session litter that survives because
a session never ran finish-and-close (OPS-3935).

Runs per-host (ssot.jobs.yml, phase:between-iteration sub-line
intake-services/hygiene/session-hygiene-audit). Local checks only, all
read-only. Emits focus-inbox signals via board-api /inbox ONLY on
anomalies — silence when clean (noise policy).

Checks:
  1. git stashes older than STASH_AGE_DAYS in session-capable checkouts
     (stashes are dead weight once archived — see finish-and-close
     tidy-up)
  2. *.local-conflict-* artifacts under ~/CascadeProjects (git-safe-pull
     leftovers; resolved content is already tracked)
  3. worktree count above WT_COUNT_MAX (GC should hold it near ~15)
  4. exec checkout > BEHIND_MAX commits behind origin/master (stale
     remote-tracking refs / broken repo-sync)

Env: BOARD_API (default idc03 tailnet), AUDIT_HOST label,
     STASH_AGE_DAYS=14, WT_COUNT_MAX=20, BEHIND_MAX=50, DRY_RUN=1.
"""
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
PC = HOME / "CascadeProjects"
API = os.environ.get(
    "BOARD_API",
    os.environ.get("RUNNER_API",
                   "https://idc03.taila0626a.ts.net:10000")).rstrip("/")
HOST = os.environ.get("AUDIT_HOST") or os.uname().nodename
STASH_AGE_DAYS = int(os.environ.get("STASH_AGE_DAYS", "14"))
WT_COUNT_MAX = int(os.environ.get("WT_COUNT_MAX", "20"))
BEHIND_MAX = int(os.environ.get("BEHIND_MAX", "50"))
DRY = os.environ.get("DRY_RUN") == "1"
ICT = timezone(timedelta(hours=7))


def _git(repo: Path, *args: str, timeout: int = 20) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def _checkout_repos() -> list[Path]:
    """Distinct main checkouts under ~/CascadeProjects (dedupe worktrees
    by git-common-dir so a repo with 20 worktrees counts once)."""
    seen, out = set(), []
    for d in sorted(PC.iterdir()) if PC.is_dir() else []:
        if not (d / ".git").exists():
            continue
        common = _git(d, "rev-parse", "--path-format=absolute",
                      "--git-common-dir").strip()
        # <main>/.git for both normal repos and linked worktrees — the
        # parent is always the main checkout root.
        main = (Path(common).parent if Path(common).name == ".git"
                else d)
        key = str(main)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def check_stashes() -> list[str]:
    """Stashes older than STASH_AGE_DAYS in any session checkout."""
    findings = []
    cutoff = datetime.now(ICT).timestamp() - STASH_AGE_DAYS * 86400
    for repo in _checkout_repos():
        lines = [l for l in _git(repo, "stash", "list").splitlines() if l]
        if not lines:
            continue
        # stash list has no dates; use `git log -g --format=%ct refs/stash`
        ts = _git(repo, "log", "-g", "--format=%ct", "refs/stash",
                  timeout=15).split()
        oldest = min((int(t) for t in ts if t.isdigit()), default=0)
        if oldest and oldest < cutoff:
            findings.append(
                f"{repo.name}: {len(lines)} stash(es), oldest "
                f"{datetime.fromtimestamp(oldest, ICT):%Y-%m-%d} "
                f">{STASH_AGE_DAYS}d")
    return findings


def check_conflict_files() -> list[str]:
    findings = []
    try:
        r = subprocess.run(
            ["find", str(PC), "-name", "node_modules", "-prune", "-o",
             "-name", "*.local-conflict-*", "-print"],
            capture_output=True, text=True, timeout=60)
        hits = [l for l in r.stdout.splitlines() if l.strip()]
        if hits:
            findings.append(
                f"{len(hits)} .local-conflict-* artifact(s) under "
                f"~/CascadeProjects (e.g. {Path(hits[0]).name})")
    except Exception:
        pass
    return findings


def check_worktrees() -> list[str]:
    findings = []
    for repo in _checkout_repos():
        n = len([l for l in _git(repo, "worktree", "list").splitlines()
                 if l.strip()])
        if n > WT_COUNT_MAX:
            findings.append(f"{repo.name}: {n} worktrees > {WT_COUNT_MAX}")
    return findings


def check_behind() -> list[str]:
    findings = []
    for repo in _checkout_repos():
        _git(repo, "fetch", "origin", "master", timeout=30)
        out = _git(repo, "rev-list", "--count", "HEAD..origin/master",
                   timeout=20).strip()
        try:
            behind = int(out)
        except ValueError:
            continue
        if behind > BEHIND_MAX:
            findings.append(f"{repo.name}: {behind} commits behind "
                            f"origin/master > {BEHIND_MAX}")
    return findings


def emit(text: str, label: str, priority: str = "low") -> bool:
    if DRY:
        print(f"[dry] would emit {label}: {text[:120]}")
        return True
    body = json.dumps({
        "label": label, "text": text, "priority": priority,
        "tags": ["hygiene", "session-close-audit"],
        "session": "session-hygiene-audit", "owner": "tony",
    }).encode()
    req = urllib.request.Request(
        API + "/inbox", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
        return True
    except Exception as e:
        print(f"inbox emit FAILED ({label}): {e}", file=sys.stderr)
        return False


def main() -> int:
    checks = [
        ("session-hygiene-stashes", check_stashes, "medium"),
        ("session-hygiene-conflicts", check_conflict_files, "low"),
        ("session-hygiene-worktrees", check_worktrees, "low"),
        ("session-hygiene-stale-checkout", check_behind, "medium"),
    ]
    fired = 0
    for label, fn, pri in checks:
        try:
            findings = fn()
        except Exception as e:
            print(f"check {label} errored: {e}", file=sys.stderr)
            continue
        for f in findings:
            fired += emit(f"[{HOST}] {f} — session-close tidy-up "
                          f"territory; see finish-and-close skill",
                          label, pri)
    print(f"session-hygiene-audit[{HOST}]: {fired} signal(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
