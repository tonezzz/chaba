#!/usr/bin/env bash
# devin-triage-reap-worktrees.sh — remove stale linked git worktrees under
# /tmp that are safe to delete: clean tree AND HEAD contained in a remote
# branch (everything pushed). Part of the devin-desktop-triage sub-line:
# 2026-12-31 five dispatch worktrees held ~4.7G tmpfs+swap on tony-dell and
# were the memory-pressure source behind the renderer code-132 crash loop.
#
# Safety contract (all must hold or the entry is skipped and reported):
#   - /tmp/<name>/.git is a FILE  -> linked worktree, not a clone
#   - worktree untouched >= MIN_AGE_HOURS (default 1 — in-flight dispatches
#     are minutes old; age alone isn't proof of staleness)
#   - `git status --porcelain` empty (no modified/untracked files)
#   - `git branch -r --contains HEAD` non-empty (all commits pushed)
#   - `git worktree remove` (no --force) succeeds — refuses locked/dirty
#
# Usage:
#   devin-triage-reap-worktrees.sh [--dry-run]
#   DEVIN_TRIAGE_REAP_MIN_AGE_HOURS=4 devin-triage-reap-worktrees.sh
#
# Prints one `REAP <path>` / `SKIP <path> <reason>` / `KEEP <path> <reason>`
# line per candidate plus a final `REAP_DONE removed=N skipped=M` summary.
set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
    case "$arg" in
        --dry-run|-n) DRY_RUN=1 ;;
        *) echo "unknown arg: $arg" >&2; exit 2 ;;
    esac
done
MIN_AGE_HOURS="${DEVIN_TRIAGE_REAP_MIN_AGE_HOURS:-1}"

removed=0
skipped=0

for gitfile in /tmp/*/.git; do
    [ -f "$gitfile" ] || continue
    wt=$(dirname -- "$gitfile")

    # too-new guard: dir mtime older than the window required
    if [ -n "$(find "$wt" -maxdepth 0 -mmin "+$((MIN_AGE_HOURS * 60))" 2>/dev/null)" ]; then
        :
    else
        echo "SKIP $wt too-new"
        skipped=$((skipped + 1))
        continue
    fi

    dirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l || echo -1)
    if [ "$dirty" != "0" ]; then
        echo "SKIP $wt dirty-or-unreadable dirty=$dirty"
        skipped=$((skipped + 1))
        continue
    fi

    remote=$(git -C "$wt" branch -r --contains HEAD 2>/dev/null | head -1 || true)
    if [ -z "$remote" ]; then
        echo "SKIP $wt unpushed HEAD not on any remote branch"
        skipped=$((skipped + 1))
        continue
    fi

    common=$(git -C "$wt" rev-parse --git-common-dir 2>/dev/null || true)
    [ -n "$common" ] || { echo "SKIP $wt no-common-dir"; skipped=$((skipped + 1)); continue; }
    common=$(realpath -- "$common" 2>/dev/null || echo "$common")

    if [ "$DRY_RUN" = "1" ]; then
        echo "KEEP $wt would-reap (dry-run) remote=$remote"
        continue
    fi
    if git --git-dir="$common" worktree remove "$wt" 2>/dev/null; then
        echo "REAP $wt remote=$remote"
        removed=$((removed + 1))
    else
        echo "SKIP $wt worktree-remove-refused"
        skipped=$((skipped + 1))
    fi
done

echo "REAP_DONE removed=$removed skipped=$skipped dry_run=$DRY_RUN"
