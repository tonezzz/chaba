#!/usr/bin/env bash
# set-dist-climax-commit.sh — commit + push set-dist-climax artifacts.
#
# Runs as ExecStart[1] of set-dist-climax-scan.service AFTER
# set_dist_climax_scan.py succeeds (oneshot chain: later steps run only on
# predecessor success). Twin of set-anomaly-scan-commit.sh: the dated
# report pair (docs/reports/set-dist-climax-<date>.{json,md}) is a
# committed file; on an exec checkout nothing else persists it.
#
# Pathspec-scoped: only set-dist-climax-* paths are staged/committed —
# never sweeps unrelated dirty files on the exec checkout.
# CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape. Push goes
# through git-safe-push.sh (safe-pull rebase + push, retry x4).
#
# Exit 0 when there is nothing to commit.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/set-dist-climax-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "set-dist-climax-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "set-dist-climax-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="set-dist-climax-scan" -c user.email="set-dist-climax-scan@chaba.local" \
    commit -qm "set-dist-climax: daily scan $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
