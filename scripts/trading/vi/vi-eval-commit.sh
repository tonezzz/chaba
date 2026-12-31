#!/usr/bin/env bash
# vi-eval-commit.sh — commit + push vi-evaluate artifacts.
#
# Runs as ExecStart[1] of vi-eval-refresh.service AFTER vi-evaluate.py
# succeeds — same pattern as vi-paper-commit.sh: pathspec-scoped so it
# never sweeps unrelated dirty files on the exec checkout;
# CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape; push via
# git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/vi-eval-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "vi-eval-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "vi-eval-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="vi-eval" -c user.email="vi-eval@chaba.local" \
    commit -qm "vi-eval: scoreboard refresh $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
