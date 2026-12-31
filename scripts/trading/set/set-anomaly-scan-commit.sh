#!/usr/bin/env bash
# set-anomaly-scan-commit.sh — commit + push set-anomaly-scan artifacts.
#
# Runs as ExecStart[1] of set-anomaly-scan.service AFTER
# set_anomaly_scan.py succeeds (oneshot chain: later steps run only on
# predecessor success). The dated report pair
# (docs/reports/set-anomaly-scan-<date>.{json,md}) is a committed file;
# on an exec checkout nothing else persists it — kanban-commit does NOT
# sweep docs/reports/set-anomaly-scan-* and git-safe-pull's
# autostash/upstream-wins would drop uncommitted updates.
#
# Pathspec-scoped like vi-paper-commit.sh / contract-intel-commit.sh:
# only set-anomaly-scan-* paths are staged/committed — never sweeps
# unrelated dirty files on the exec checkout. CHABA_ROLE_COMMIT_OK=1 is
# the documented exec-role escape. Push goes through git-safe-push.sh
# (safe-pull rebase + push, retry x4) per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit (holiday skip or the artifacts
# were already committed by a previous run).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/set-anomaly-scan-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "set-anomaly-scan-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "set-anomaly-scan-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="set-anomaly-scan" -c user.email="set-anomaly-scan@chaba.local" \
    commit -qm "set-anomaly-scan: daily scan $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
