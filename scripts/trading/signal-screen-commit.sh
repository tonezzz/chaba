#!/usr/bin/env bash
# signal-screen-commit.sh — commit + push the regenerated eligible-cell
# canon after signal-screen-refresh runs the screens.
#
# Same pattern as trl-sweep-commit.sh / vi-eval-commit.sh: pathspec-
# scoped so it never sweeps unrelated dirty files on the exec checkout;
# CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape; push via
# git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"

SPEC='docs/reports/signal-screen-eligible.json'

git add -- $SPEC
if git diff --cached --quiet -- $SPEC; then
    echo "signal-screen-commit: no eligible-cell changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="signal-screen-refresh" \
    -c user.email="signal-screen-refresh@chaba.local" \
    commit -qm "signal-screen: eligible-cell refresh $(date '+%F')" -- $SPEC

exec bash scripts/git-safe-push.sh "$REPO"
