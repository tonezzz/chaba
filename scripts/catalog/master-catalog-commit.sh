#!/usr/bin/env bash
# master-catalog-commit.sh — pathspec-scoped commit+push of the generated
# master catalog. Same pattern as vi-eval-commit.sh / vi-paper-commit.sh:
# exec-role escape + git-safe-push. Exit 0 when nothing changed.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"
SPEC='docs/ssot/generated/master-catalog.yml'
git add -- "$SPEC"
if git diff --cached --quiet -- "$SPEC"; then
    echo "master-catalog-commit: no changes"
    exit 0
fi
CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="master-catalog" -c user.email="master-catalog@chaba.local" \
    commit -qm "master-catalog: rebuild $(date '+%F')" -- "$SPEC"
exec bash scripts/git-safe-push.sh "$REPO"
