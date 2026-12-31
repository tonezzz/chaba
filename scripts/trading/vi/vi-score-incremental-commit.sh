#!/usr/bin/env bash
# vi-score-incremental-commit.sh — commit + push incremental scorecard
# and merged flags report artifacts.
#
# Twin of vi-scoreboard-commit.sh for vi-score-incremental-weekly (card
# vi-scorecard-coverage-new-listings). Runs as ExecStart[1] of
# vi-score-incremental-weekly.service AFTER vi-score-incremental.py
# succeeds (oneshot chain). Artifacts are committed files; on an exec
# checkout nothing else persists them — kanban-commit does not sweep
# docs/reports/vi-score-incremental-* or docs/reports/vi-flags-2*.
#
# Pathspec-scoped: only the incremental scorecard pair and the dated
# vi-flags-2* pair are staged/committed — never sweeps unrelated dirty
# files. CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape
# (secrets-vault-sync precedent). Push via git-safe-push.sh per the
# non-served-checkout rule.
#
# Exit 0 when there is nothing to commit (coverage already complete).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
FILES=(docs/reports/vi-score-incremental-*.json
       docs/reports/vi-score-incremental-*.md
       docs/reports/vi-flags-2*.json
       docs/reports/vi-flags-2*.md)
if [ ${#FILES[@]} -eq 0 ]; then
    echo "vi-score-incremental-commit: no artifacts present"
    exit 0
fi

git add -- "${FILES[@]}"
if git diff --cached --quiet -- "${FILES[@]}"; then
    echo "vi-score-incremental-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="vi-score-incremental" \
    -c user.email="vi-score-incremental@chaba.local" \
    commit -qm "vi-score-incremental: coverage refresh $(date '+%F')" \
    -- "${FILES[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
