#!/usr/bin/env bash
# vi-scoreboard-commit.sh — commit + push vi-scoreboard report artifacts.
#
# Twin of vi-paper-commit.sh for the weekly unified scoreboard (card
# vi-scoreboard-weekly-job / OPS-2550). Runs as ExecStart[1] of
# vi-scoreboard-weekly.service AFTER vi-scoreboard.py succeeds (oneshot
# chain). The dated report pair (docs/reports/vi-scoreboard-<date>.{md,
# json}) is a committed file; on an exec checkout nothing else persists
# it — kanban-commit does not sweep docs/reports/vi-scoreboard-*.
#
# Pathspec-scoped: only vi-scoreboard-* paths are staged/committed —
# never sweeps unrelated dirty files. CHABA_ROLE_COMMIT_OK=1 is the
# documented exec-role escape (secrets-vault-sync precedent). Push via
# git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/vi-scoreboard-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "vi-scoreboard-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "vi-scoreboard-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="vi-scoreboard" -c user.email="vi-scoreboard@chaba.local" \
    commit -qm "vi-scoreboard: weekly rollup $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
