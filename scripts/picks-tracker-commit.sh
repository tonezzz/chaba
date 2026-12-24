#!/usr/bin/env bash
# picks-tracker-commit.sh — commit + push picks-tracker artifacts.
#
# Runs as ExecStart[1] of picks-tracker.service AFTER picks_tracker.py
# succeeds (oneshot chain). The report pair
# (docs/reports/picks-tracker-<date>.{json,md}) is a committed file;
# on an exec checkout nothing else persists it — kanban-commit does
# NOT sweep docs/reports/picks-tracker-* and git-safe-pull's
# autostash/upstream-wins would drop uncommitted updates.
#
# Pathspec-scoped like set-anomaly-scan-commit.sh: only picks-tracker-*
# paths are staged/committed — never sweeps unrelated dirty files on
# the exec checkout. CHABA_ROLE_COMMIT_OK=1 is the documented
# exec-role escape. Push goes through git-safe-push.sh.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/picks-tracker-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "picks-tracker-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "picks-tracker-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="picks-tracker" -c user.email="picks-tracker@chaba.local" \
    commit -qm "picks-tracker: daily basket report $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
