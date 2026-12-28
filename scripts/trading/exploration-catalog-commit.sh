#!/usr/bin/env bash
# exploration-catalog-commit.sh — commit + push unified trading exploration
# catalog artifacts (docs/reports/trading-lifecycle/exploration-catalog.{md,json}).
#
# Runs as ExecStart[1] of trading-exploration-catalog.service AFTER
# exploration-catalog.py --publish succeeds — exact twin of
# trl-sweep-commit.sh: pathspec-scoped, CHABA_ROLE_COMMIT_OK=1 exec escape,
# push via git-safe-push.sh. Exit 0 when nothing changed.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"

SPEC='docs/reports/trading-lifecycle/exploration-catalog.md docs/reports/trading-lifecycle/exploration-catalog.json'

git add -- $SPEC
if git diff --cached --quiet -- $SPEC; then
    echo "exploration-catalog-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="exploration-catalog" -c user.email="exploration-catalog@chaba.local" \
    commit -qm "exploration-catalog: weekly Idea->Theory rollup $(date '+%F')" -- $SPEC

exec bash scripts/git-safe-push.sh "$REPO"
