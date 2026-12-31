#!/usr/bin/env bash
# vi-paper-commit.sh — commit + push vi-paper refresh artifacts.
#
# Runs as ExecStart[1] of vi-paper-refresh.service AFTER vi-paper.py
# succeeds (oneshot chain: later steps run only on predecessor success).
# The ledger (docs/reports/vi-paper-ledger.json) and dated report pair
# (docs/reports/vi-paper-<date>.{md,json}) are committed files; on an
# exec checkout nothing else persists them — kanban-commit only sweeps
# its declared producer paths and git-safe-pull's autostash/upstream-
# wins would drop uncommitted updates.
#
# Pathspec-scoped like secrets-vault-sync.py: only vi-paper-* paths are
# staged/committed — never sweeps unrelated dirty files on the exec
# checkout. CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape
# (same as secrets-vault-sync). Push goes through git-safe-push.sh
# (safe-pull rebase + push, retry x4) per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit (refresh was a no-op or the
# artifacts were already committed by a previous run).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/vi-paper-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "vi-paper-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "vi-paper-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="vi-paper" -c user.email="vi-paper@chaba.local" \
    commit -qm "vi-paper: quarterly refresh $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
