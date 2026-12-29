#!/usr/bin/env bash
# lab-data-commit.sh — commit + push git-tracked job-output data refreshes.
#
# Generalized form of gold-thb-usd-data-commit.sh (card
# gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27 / OPS-2707, Tony-
# approved option (a) 2026-12-23) extended to a declared pathspec list
# per caller (card etoro-catalog-refresh-has-no-commit-path-2da7b2 /
# OPS-3242). Per-job wrappers (gold-thb-usd-data-commit.sh,
# etoro-data-commit.sh) pin their own label + scope and are wired as a
# later ExecStart of the producing job, so the commit runs minutes
# after collection — shrinking the uncommitted-WIP window (the loss
# surface behind the 2026-12-24 sweep stash + autostash-pop sidecars)
# from ~days to ~minutes.
#
# Usage: lab-data-commit.sh <commit-label> <git-pathspec> [pathspec...]
#   e.g. lab-data-commit.sh etoro-catalog data/etoro
#   LAB_COMMIT_PREFIX overrides the "lab data" message prefix for
#   non-lab callers (e.g. ha-ui-commit.sh uses "ha ui").
#
# Scope rules (unchanged from the gold script):
# - `git add -u -- <pathspecs>` stages TRACKED modifications only —
#   never `git add <dir>`, which fails rc=1 under the root .gitignore
#   `data/` rule when the dir also holds ignored panels, and never
#   sweeps unrelated dirty files on the exec checkout.
# - Gitignored payloads deliberately stay out of git; they reach other
#   hosts via the nightly chaba-data-sync tier mirror
#   (docs/kb/shared-data-tier.md).
# - CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape; push
#   goes through git-safe-push.sh (safe-pull rebase + push, retry x4)
#   per the non-served-checkout rule. kanban-commit on idc03 then
#   converges the commit to every other checkout.
#
# Exit 0 when there is nothing to commit (holiday/no-new-bar day or a
# previous run already committed). Commit/push failure exits non-zero
# so emit_run records rc!=0 instead of silently drifting stale again.
set -euo pipefail

if [ "$#" -lt 2 ]; then
    echo "usage: $0 <commit-label> <git-pathspec> [pathspec...]" >&2
    exit 2
fi
LABEL="$1"
shift
SPECS=("$@")

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

git add -u -- "${SPECS[@]}"
if git diff --cached --quiet -- "${SPECS[@]}"; then
    echo "lab-data-commit[$LABEL]: no data changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="lab-data" -c user.email="lab-data@chaba.local" \
    commit -qm "${LAB_COMMIT_PREFIX:-lab data}: $LABEL refresh $(date '+%F')" -- "${SPECS[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
