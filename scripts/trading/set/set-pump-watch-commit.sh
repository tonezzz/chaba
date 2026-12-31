#!/usr/bin/env bash
# set-pump-watch-commit.sh — commit + push set-pump-watch artifacts.
# ExecStart[1] of set-pump-watch.service; twin of set-dist-climax-commit.sh.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(docs/reports/set-pump-watch-*)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "set-pump-watch-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "set-pump-watch-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="set-pump-watch" -c user.email="set-pump-watch@chaba.local" \
    commit -qm "set-pump-watch: daily brief $(date '+%F')" -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
