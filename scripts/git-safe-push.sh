#!/usr/bin/env bash
# git-safe-push — the standard push for non-dell chaba checkouts.
#
# Dell's kanban-commit.timer pushes every ~15min, so a plain `git push`
# from any satellite checkout races it constantly. This wraps the
# standard retry loop: safe-pull (rebase+autostash, generated paths
# upstream-wins) then push, up to N attempts.
#
# Detached HEAD (dispatch worktrees): pushes HEAD:<target> resolved from
# the upstream branch or the remote's default branch; fails fast if
# neither is resolvable.
#
# Usage:  git-safe-push.sh [repo-dir] [dest-ref]
#         dest-ref (e.g. master) pushes HEAD:<dest> and rebases onto
#         origin/<dest> — use for worktree sessions merging to master,
#         where the checked-out branch's own upstream is the WRONG target.
# Env:    SAFE_PUSH_ATTEMPTS   retry count (default 4)
#         SAFE_PULL_UPSTREAM   upstream ref (default: @{upstream})
# Exit:   0 pushed; 1 gave up (manual resolution needed)
#
# No push credentials on this host? Fallbacks that need no local creds:
# bundle the work (`git bundle create /tmp/x.bundle origin/master..<branch>`),
# scp it to a push-capable host (tony-dell), there `git fetch /tmp/x.bundle
# <ref>` then `git push origin FETCH_HEAD:master` — or POST it to board-api
# /patch-relay for merge-sweep (scripts/board/dispatch_repos.py relay_session).
# Do NOT bake credentials into this checkout to work around the gap —
# card the missing cred (runner-push-cred-gap pattern).
set -uo pipefail

# Never block on a credential/host-key prompt — an unattended push that
# hangs here stalls the whole retry loop (and any caller timer).
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes -o ConnectTimeout=15}"

REPO="${1:-$PWD}"
DEST_ARG="${2:-}"
cd "$REPO" || exit 2
HERE="$(dirname "$0")"
ATTEMPTS="${SAFE_PUSH_ATTEMPTS:-4}"
REMOTE="$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null | cut -d/ -f1)"
REMOTE="${REMOTE:-origin}"
BRANCH="$(git branch --show-current)"
DEST=""

if [ -n "$DEST_ARG" ]; then
  # explicit destination (KNB-3573): HEAD:<dest>, rebase onto origin/<dest>.
  # sidesteps ambiguous @{upstream} on session worktrees whose branch
  # tracks a stale feature ref.
  DEST="${DEST_ARG#origin/}"
  PUSH_SPEC="HEAD:$DEST"
elif [ -n "$BRANCH" ]; then
  PUSH_SPEC="$BRANCH"
else
  # Detached HEAD (dispatch worktrees): `git branch --show-current` is
  # empty, so pushing "$BRANCH" would run `git push origin ''` and burn
  # every retry on safe-pull. Resolve the target instead: the upstream
  # branch if HEAD tracks one, else the remote's default branch
  # (refs/remotes/<remote>/HEAD symref). Push HEAD:<target> explicitly.
  UPSTREAM="$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)"
  if [ -n "$UPSTREAM" ]; then
    REMOTE="${UPSTREAM%%/*}"
    DEST="${UPSTREAM#*/}"
    PUSH_SPEC="HEAD:$DEST"
  else
    DEST="$(git symbolic-ref --short "refs/remotes/$REMOTE/HEAD" 2>/dev/null | sed "s|^$REMOTE/||")"
    if [ -z "$DEST" ]; then
      echo "git-safe-push: detached HEAD and no upstream/default-branch target resolvable." >&2
      echo "git-safe-push: push manually, e.g. 'git push $REMOTE HEAD:master'" >&2
      exit 1
    fi
    PUSH_SPEC="HEAD:$DEST"
  fi
fi

# Pre-flight: count local commits this push would carry. Zero is a legal
# no-op (pure sync), but it also masks a hook-blocked commit — the caller
# believes work shipped when nothing did (OPS-2248, exec-checkout trap).
# Warn loudly; still push — callers may use this just to sync.
AHEAD_REF="$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)"
if [ -n "$DEST" ]; then
  AHEAD_REF="$REMOTE/$DEST"
elif [ -z "$AHEAD_REF" ] && [ -n "$BRANCH" ]; then
  AHEAD_REF="$REMOTE/$BRANCH"
fi
if [ -n "$AHEAD_REF" ]; then
  AHEAD="$(git rev-list --count "$AHEAD_REF..HEAD" 2>/dev/null || echo '?')"
  if [ "$AHEAD" = "0" ]; then
    echo "git-safe-push: WARNING — HEAD is 0 commits ahead of $AHEAD_REF;" >&2
    echo "  this push only re-states remote state. If you just committed," >&2
    echo "  check 'git log -1' — a blocked hook (role/evidence gate) may" >&2
    echo "  have eaten the commit." >&2
  fi
fi

for i in $(seq 1 "$ATTEMPTS"); do
  if git push -q "$REMOTE" "$PUSH_SPEC" 2>/dev/null; then
    echo "git-safe-push: pushed $PUSH_SPEC -> $REMOTE (attempt $i)"
    exit 0
  fi
  echo "git-safe-push: push raced upstream, rebasing (attempt $i/$ATTEMPTS)" >&2
  # Fast path (2026-12-19 push-starvation fix): a clean tracked tree
  # cannot hit safe-pull's untracked-collision/autostash-resurrection
  # cases, so bare fetch+rebase (~1-2s race window vs ~6-10s for the
  # full pull) wins far more often during upstream commit bursts.
  # Rebase failure — real conflict or untracked overwrite — aborts
  # and falls through to safe-pull, which keeps its hardened path.
  REBASE_TGT="${DEST:-$BRANCH}"
  if git diff --quiet && git diff --cached --quiet; then
    git fetch -q "$REMOTE" "$REBASE_TGT" 2>/dev/null
    if git rebase -q "$REMOTE/$REBASE_TGT" >/dev/null 2>&1; then
      continue
    fi
    git rebase --abort >/dev/null 2>&1 \
      || git rebase --quit >/dev/null 2>&1 || true
  fi
  "$HERE/git-safe-pull.sh" "$REPO" >/dev/null 2>&1 || {
    echo "git-safe-push: safe-pull failed — manual resolution needed" >&2
    exit 1
  }
done
echo "git-safe-push: gave up after $ATTEMPTS attempts" >&2
exit 1
