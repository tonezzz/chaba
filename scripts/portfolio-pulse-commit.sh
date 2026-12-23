#!/usr/bin/env bash
# portfolio-pulse-commit.sh — commit + push portfolio-pulse artifacts.
#
# Twin of vi-paper-commit.sh (OPS-2547): the dated report pair
# docs/reports/portfolio-pulse-<date>.{md,json} is a committed file;
# on an exec checkout nothing else persists it — kanban-commit only
# sweeps its declared producer paths.
#
# Pathspec-scoped: only portfolio-pulse-* paths are staged/committed —
# never sweeps unrelated dirty files on the exec checkout.
# CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape. Push goes
# through git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/portfolio-pulse-* docs/reports/portfolio-equity.*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "portfolio-pulse-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "portfolio-pulse-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="portfolio-pulse" -c user.email="portfolio-pulse@chaba.local" \
    commit -qm "portfolio-pulse: daily report $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
