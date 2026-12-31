#!/usr/bin/env bash
# vi-us-paper-commit.sh — commit + push vi-us-paper refresh artifacts.
#
# Twin of vi-paper-commit.sh for the US shadow book (card
# vi-us-shadow-book-start-accumulating-us-7dcd7a / OPS-2440). Runs as
# ExecStart[1] of vi-us-paper-refresh.service AFTER vi-us-paper.py
# succeeds (oneshot chain). The ledger
# (docs/reports/vi-us-paper-ledger.json) and dated report pair
# (docs/reports/vi-us-paper-<date>.{md,json}) are committed files; on
# an exec checkout nothing else persists them.
#
# Pathspec-scoped: only vi-us-paper-* paths are staged/committed —
# never sweeps unrelated dirty files. CHABA_ROLE_COMMIT_OK=1 is the
# documented exec-role escape (secrets-vault-sync precedent). Push via
# git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/vi-us-paper-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "vi-us-paper-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "vi-us-paper-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="vi-us-paper" -c user.email="vi-us-paper@chaba.local" \
    commit -qm "vi-us-paper: weekly US shadow refresh $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
