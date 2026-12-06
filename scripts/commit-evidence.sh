#!/usr/bin/env bash
# commit-evidence.sh — chaba "evidence-complete mode" commit + push wrapper.
#
# Policy (docs/kb/ansible-fleet-change-procedure.md, "Evidence-complete mode";
# .husky/pre-commit checkout-role guard). Commits + pushes ONLY when every
# safeguard still passes. NOTHING here weakens an existing gate; this wrapper
# does not set CHABA_ROLE_COMMIT_OK, does not edit policy, does not stage
# anything you didn't stage, does not push unless explicitly requested, and
# does not auto-commit your working tree. Push honors repo push guards.
#
# Pre-conditions you must satisfy (fail-closed):
#   * staged changes already `git add`-ed; nothing else is staged
#   * evidence bundle dir with:
#       evidence-complete      marker file (written only after verification)
#       evidence.md            non-empty evidence record
#   * no pending human decision; not disruptive / not DR / not irreversible
#   * verification already done (ansible-first verify + restore + checks):
#       job SSOT + KB filed; `--check`/testzip/sha256/restore-tested;
#       no secrets staged; no docs/ada-memory/personal; nothing hard-to-undo
# The hook STILL re-runs: privacy + SSOT validation + ssot-optimize +
# fast pytest + syntax + single-writer warnings. If any fails, no commit.
#
# Usage:
#   scripts/commit-evidence.sh -m "msg" --evidence-dir DIR [--push [remote branch]]
#     CHABA_EVIDENCE_DIR=DIR  (env alternative)
# Defaults: NO push. --push required. Fail-closed on any missing requirement.
set -euo pipefail

EVIDENCE_DIR="${CHABA_EVIDENCE_DIR:-}"
PUSH=0
PUSH_REMOTE="origin"
PUSH_BRANCH=""
MSG=""
ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    -m|--message) MSG="$2"; shift 2;;
    --evidence-dir) EVIDENCE_DIR="$2"; shift 2;;
    --push) PUSH=1; shift;;
    --push-remote) PUSH_REMOTE="$2"; shift 2;;
    --push-branch) PUSH_BRANCH="$2"; shift 2;;
    *) ARGS+=("$1"); shift;;
  esac
done

die() { echo "commit-evidence: $*" >&2; exit 1; }

[ -n "$MSG" ] || die "need -m/--message"
[ -n "$EVIDENCE_DIR" ] || die "need --evidence-dir DIR or CHABA_EVIDENCE_DIR"
[ -d "$EVIDENCE_DIR" ] || die "evidence dir missing: $EVIDENCE_DIR"
[ -f "$EVIDENCE_DIR/evidence-complete" ] || die "missing $EVIDENCE_DIR/evidence-complete marker (write only after verification)"
[ -s "$EVIDENCE_DIR/evidence.md" ] || die "missing/empty $EVIDENCE_DIR/evidence.md"

# hard guards — never weaken
if git diff --cached --name-only | grep -qE '(^|/)docs/ada-memory/personal/'; then
  die "privacy: docs/ada-memory/personal/** staged; repo is public"
fi
if git diff --cached --name-only | grep -qE '\.(env|pem|key)$|secrets/'; then
  die "secrets-looking path staged"
fi
if [ -z "$(git diff --cached --name-only)" ]; then
  die "nothing staged"
fi

cd "$(git rev-parse --show-toplevel)"

# evidence-complete hook contract (this wrapper does NOT set CHABA_ROLE_COMMIT_OK)
export CHABA_EVIDENCE_COMPLETE=1
export CHABA_EVIDENCE_DIR="$EVIDENCE_DIR"
export CHABA_NO_PENDING_HUMAN_DECISION=1   # caller asserts by invoking
export CHABA_NOT_DISRUPTIVE_DR_OP=1       # caller asserts by invoking

echo "commit-evidence: evidence bundle OK; hook still runs all validations..." >&2
git commit -m "$MSG" "${ARGS[@]}"

if [ "$PUSH" = "1" ]; then
  [ -n "$PUSH_BRANCH" ] || PUSH_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
  echo "commit-evidence: pushing $PUSH_REMOTE $PUSH_BRANCH (repo push guards still apply)..." >&2
  git push "$PUSH_REMOTE" "$PUSH_BRANCH"
fi
