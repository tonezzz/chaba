#!/usr/bin/env bash
# data-assets-db-commit.sh — commit + push the DB-tier asset catalog.
#
# Runs as ExecStart[1] of data-assets-db-regen.service AFTER
# data-asset-catalog-db.py succeeds (oneshot chain: later steps run only
# on predecessor success). docs/ssot/generated/data-assets-db.yml is a
# committed generated file; on the tony-dell exec checkout nothing else
# persists it — kanban-commit only sweeps the idc03 served checkout and
# git-safe-pull's autostash/upstream-wins would drop uncommitted updates.
#
# Pathspec-scoped like set-anomaly-scan-commit.sh / vi-paper-commit.sh:
# only the catalog file is staged/committed — never sweeps unrelated
# dirty files on the exec checkout. CHABA_ROLE_COMMIT_OK=1 is the
# documented exec-role escape. Push goes through git-safe-push.sh
# (safe-pull rebase + push, retry x4) per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit (probe produced identical
# output or was already committed by a previous run).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

SPEC=(docs/ssot/generated/data-assets-db.yml)

if [ ! -f "${SPEC[0]}" ]; then
    echo "data-assets-db-commit: ${SPEC[0]} missing — producer did not write it"
    exit 1
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "data-assets-db-commit: no catalog changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="data-assets-db-regen" -c user.email="data-assets-db-regen@chaba.local" \
    commit -qm "data-assets-db-regen: weekly DB-tier catalog $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
