#!/usr/bin/env bash
# trl-sweep-commit.sh — commit + push TRL sweep artifacts.
#
# Runs as ExecStart[1] of trading-lifecycle-sweep.service AFTER
# trl_sweep.py --apply succeeds — same pattern as vi-eval-commit.sh:
# pathspec-scoped so it never sweeps unrelated dirty files on the exec
# checkout; CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape;
# push via git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"

SPEC='docs/reports/trading-lifecycle/sweep-*.md docs/reports/trading-lifecycle/sweep-*.json docs/reports/trading-lifecycle/stage-map.json'

git add -- $SPEC
if git diff --cached --quiet -- $SPEC; then
    echo "trl-sweep-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="trl-sweep" -c user.email="trl-sweep@chaba.local" \
    commit -qm "trl-sweep: weekly lifecycle sweep $(date '+%F')" -- $SPEC

exec bash scripts/git-safe-push.sh "$REPO"
