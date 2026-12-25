#!/usr/bin/env bash
# apply-error-hints-patch.sh — re-apply the OpenChamber error-hints
# patch to an installed @openchamber/web package.
#
# The patch extends toServerError() in
# build/server/lib/event-stream/translate-v2.js so that:
#   1. SessionError.response.body and retryAfterMs survive translation
#      (the UI already renders them via SessionErrorNotice /
#      ErrorResponseDetails — the translator was dropping them).
#   2. LiteLLM budget_exceeded failures get a self-explanatory hint
#      naming the key alias (e.g. ocb = the shared/free OpenChamber
#      gateway key) plus the raise/reset options, instead of the bare
#      "Budget has been exceeded!" line. Added 2026-12-25 after the
#      OPS-3240 incident (card openchamber-litellm-budget-error-hint /
#      OPS-3344).
#
# Like apply-models-status-patch.sh, node_modules is not a source of
# truth: every `npm i -g @openchamber/web` restores pristine files.
# openchamber-update.service runs this via ExecStartPost BEFORE
# restarting openchamber.service; if the patch stops applying
# (upstream changed the context), the update unit FAILS LOUDLY instead
# of silently dropping the feature.
#
# NOTE: the models.status patch (openchamber-models-status.patch) is
# currently stale against @openchamber/web >= 2.11 — it no longer
# applies and the feature is absent on the live install. Regenerate
# both patches together on the next version bump.
#
# Usage: apply-error-hints-patch.sh [PREFIX]
#   PREFIX defaults to $HOME/.local/node (the openchamber install prefix).
#
# Exit: 0 = patch present (applied now or already there); 1 = could not
# apply — requires regenerating the patch for the new upstream version.
set -euo pipefail

PREFIX="${1:-$HOME/.local/node}"
PKG="$PREFIX/lib/node_modules/@openchamber/web"
PATCH_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/openchamber-error-hints.patch"
MARKER="litellmBudgetDetails"
MARKER_FILE="$PKG/build/server/lib/event-stream/translate-v2.js"

PATCHED_FILES=(
  build/server/lib/event-stream/translate-v2.js
)

[ -d "$PKG" ] || { echo "ERROR: package not found at $PKG" >&2; exit 1; }
[ -f "$PATCH_FILE" ] || { echo "ERROR: patch file missing: $PATCH_FILE" >&2; exit 1; }

if grep -q "$MARKER" "$MARKER_FILE" 2>/dev/null; then
  echo "error-hints patch already applied in $PKG — nothing to do"
  exit 0
fi

echo "applying $PATCH_FILE to $PKG"
if ! patch --dry-run -p1 -d "$PKG" < "$PATCH_FILE" > /dev/null; then
  echo "ERROR: patch does not apply cleanly — upstream @openchamber/web changed." >&2
  echo "Regenerate stacks/idc02/openchamber/openchamber-error-hints.patch" >&2
  echo "against the new version (see card openchamber-litellm-budget-error-hint / OPS-3344)." >&2
  exit 1
fi
patch -p1 -d "$PKG" < "$PATCH_FILE" > /dev/null

NODE="$HOME/.local/node24/bin/node"
[ -x "$NODE" ] || NODE="$(command -v node || true)"
if [ -n "$NODE" ]; then
  for f in "${PATCHED_FILES[@]}"; do
    "$NODE" --check "$PKG/$f" > /dev/null
  done
fi

echo "error-hints patch applied and syntax-checked in $PKG"
