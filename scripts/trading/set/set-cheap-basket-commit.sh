#!/usr/bin/env bash
# set-cheap-basket-commit.sh — commit + push cheap-basket artifacts.
# ExecStart[4] of set-cheap-basket-refresh.service; twin of
# set-dist-climax-commit.sh. Pathspec-scoped to basket outputs only.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$REPO"

shopt -s nullglob
SPEC=(
  experiments/trading-strategy-eval/set_cheap_basket.csv
  experiments/trading-strategy-eval/set_cheap_basket_distress.csv
  experiments/trading-strategy-eval/set_cheap_basket_profit.csv
  docs/reports/set-cheap-basket-*.md
)

if [ "${#SPEC[@]}" -eq 0 ]; then
    echo "set-cheap-basket-commit: no artifact files"
    exit 0
fi

git add -- "${SPEC[@]}"
if git diff --cached --quiet -- "${SPEC[@]}"; then
    echo "set-cheap-basket-commit: no artifact changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="set-cheap-basket-refresh" \
    -c user.email="set-cheap-basket-refresh@chaba.local" \
    commit -qm "set-cheap-basket: monthly refresh $(date '+%F')" \
    -- "${SPEC[@]}"

exec bash scripts/git-safe-push.sh "$REPO"
