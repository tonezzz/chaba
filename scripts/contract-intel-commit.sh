#!/usr/bin/env bash
# contract-intel-commit.sh — commit + push contract-intel report artifacts.
#
# Runs at the end of the contract-intel-* jobs on tony_dell AFTER
# contract_scan.py succeeds (oneshot chain). The dated report pair
# (docs/reports/contract-intel-<date>.{md,json}) is a committed file;
# on an exec checkout nothing else persists it — kanban-commit does NOT
# sweep docs/reports/contract-intel-* and git-safe-pull's
# autostash/upstream-wins would drop uncommitted updates.
#
# Pathspec-scoped like vi-paper-commit.sh / vi-verdict-commit.sh:
# only contract-intel-* paths are staged/committed — never sweeps
# unrelated dirty files on the exec checkout. CHABA_ROLE_COMMIT_OK=1 is
# the documented exec-role escape. Push goes through git-safe-push.sh
# (safe-pull rebase + push, retry x4) per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/contract-intel-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "contract-intel-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "contract-intel-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="contract-intel" -c user.email="contract-intel@chaba.local" \
    commit -qm "contract-intel: daily scan $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
