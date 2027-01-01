#!/usr/bin/env bash
# git-safe-pull — `git pull --rebase --autostash` hardened for unattended use.
#
# The recurring stall (card kanban-commit-single-writer): autostash only
# covers TRACKED changes, so a pull that adds a file already present as
# untracked dies with "untracked working tree files would be overwritten"
# and waits for a human. This script removes the stall classes:
#
#   1. fetch, then walk every incoming upstream path and resolve untracked
#      blockers BEFORE the pull: identical content -> drop the local file
#      (upstream wins, nothing lost); different -> rename aside to
#      <path>.local-<ts> so the pull proceeds and nothing is silently lost.
#      An untracked file sitting where upstream needs a directory is moved
#      aside the same way.
#   2. pull --rebase --autostash; conflicts limited to generated paths
#      (SAFE_PULL_GENERATED_RE) resolve upstream-wins (--ours mid-rebase),
#      preserving the dropped local side as <path>.local-conflict-<ts>.
#      Default generated set includes stacks/web/public/apps/ha/ssot.ui.ha.yml:
#      network-scan-tony rebuilds it every 15m in the exec checkout, so it
#      otherwise wedges chaba-repo-sync on every upstream refresh.
#      Conflicts outside generated paths abort the rebase and exit 1 —
#      manual resolution, next run retries.
#   3. autostash-pop conflicts resolve EVERY contested path to HEAD.
#      Generated paths keep the old upstream-wins resolution; kanban
#      card YAMLs additionally preserve the stash side (stage 3) as
#      <path>.local-conflict-<ts> so step 5's reconcile folds the raced
#      board write back instead of dropping it
#      (board-api-queue-write-verify-lost-race-f85f2f). Since card
#      exec-sync-autostash-conflict-codefile (incident 2026-11-09 —
#      conflict markers left in scripts/ada/timer-sentinel.py
#      SyntaxError'd the systemd job on every tick while the sync still
#      reported success) NON-generated paths get the same safe
#      treatment: the stash side is preserved as a .local-conflict-*
#      sidecar and the worktree file resets to HEAD, so no live file
#      ever carries <<<<<<< markers. Any non-generated pop conflict —
#      or a retained autostash that could not be dropped — fails the
#      run so chaba-repo-sync surfaces it instead of reporting success
#      on a tree that needed manual merge. When every contested path
#      resolves (nothing kept for a human),
#      the stash's contested hunks are superseded upstream-wins and its
#      clean hunks already landed — the retained entry is pure
#      resurrection fuel (card safe-pull-autostash-resurrection), so it
#      is archived to ~/.local/share/chaba-stash-archive/ and DROPPED.
#      Unresolved leftovers keep the stash for manual recovery.
#   4. periodic autostash GC: retained autostash entries older than
#      SAFE_PULL_AUTOSTASH_GC_DAYS (default 7) are archived the same way
#      then dropped — the pile is the reservoir stale card states
#      resurrect from. Named (human) stashes are never touched.
#   5. on exit (any path), scripts/board/reconcile-local-conflicts.py
#      folds each card .local-conflict-* back into its canonical card —
#      the preserved side usually holds a board write that raced the
#      pull. Merge failures keep the file and flag the card in review.
#   6. card-union merge driver (card
#      kanban-commit-reconcile-rebase-deadlocks-4d95a9, incident
#      2026-10-23): docs/ssot/kanban/cards/*.yml is bound to a custom
#      driver (scripts/board/merge-card-yaml.py) so a card that diverged
#      semantically on both sides merges INLINE — comms unioned, scalars
#      won by the newer `updated` — instead of stopping every replayed
#      rebase step until the 25-step guard aborts and deadlocks the
#      sweep. Armed here (merge.card-union.driver + info/attributes) so
#      it applies even while replaying commits whose trees predate the
#      committed .gitattributes.
#   7. merge fallback: when the rebase still cannot complete (too many
#      conflicted steps, --continue failure), one `git merge $UPSTREAM`
#      replaces the whole replay — a single conflict point where cards
#      union via the driver and other generated paths resolve
#      upstream-wins (--theirs mid-merge), local side preserved as
#      .local-conflict-* like the rebase path. Conflicts outside
#      generated paths still abort and exit 1.
#   8. tail step (every run, incl. no-op ticks):
#      scripts/devin/sync-runner-tools.sh refreshes the ~/.local/bin
#      runner-tooling snapshots (runner-agent, devin-dispatch, ...)
#      from the canonical checkout — installed copies self-heal within
#      one sync cycle instead of drifting until a manual scp.
#      stacks/services/ada-scenario-runner/stage-sync.sh does the same
#      for the ~/.local/share/ada-scenario-runner staged copies
#      (OPS-2067) — repo changes reach the smoke ExecCondition gate and
#      weekly-suite wrapper without a manual install.sh.
#   9. gc hygiene tail step (card
#      git-reflog-pruned-commits-warning-storm-idc03): reap stale
#      <gitdir>/gc.log files (their presence disables `git gc --auto`
#      fleet-wide until removed by hand) and surgically heals reflogs
#      that reference pruned commits — details at _gc_hygiene.
#
# Board write flock: before any worktree mutation the script takes the
# same flock board-api.py holds across save()'s card read-modify-write
# (SAFE_PULL_BOARD_LOCK, default /tmp/board-api.lock). board-api's
# commit worker runs after the flock is released but probes it and
# defers while this pull holds it, so a queued commit still can't land
# mid-autostash — the window that ate comms/column moves via failed
# stash pops (card board-api-writes-eaten-by-autostash-pops-515009).
# The render flock (SAFE_PULL_RENDER_LOCK, default
# /tmp/board-render.lock) is taken first — same order as
# board-render-guard — so no render reads the tree mid-stash.
# Wait is bounded (SAFE_PULL_BOARD_LOCK_WAIT_S, default 60s): a wedged
# writer must not deadlock pull convergence — on timeout it pulls
# anyway and logs. Hosts without board-api just create+hold the file.
# Lock scoping: when board-api has written <lock>.repo (its served
# checkout path), a pull of a DIFFERENT checkout skips the lock — the
# autostash window it guards lives in the served tree, and stealing the
# lock for a whole pull phase stalls every API write (2026-11-16).
#
# Usage:  git-safe-pull.sh [repo-dir]
# Env:    SAFE_PULL_UPSTREAM          upstream ref (default: @{upstream}
#                                     or origin/master)
#         SAFE_PULL_GENERATED_RE      regex of upstream-wins paths
#                                     (default: producer-owned paths
#                                     under docs/ssot/ — see GENERATED_RE)
#         SAFE_PULL_AUTOSTASH_GC_DAYS drop autostash entries older than
#                                     N days (default 7; 0 disables GC)
#         SAFE_PULL_GCLOG_MIN_AGE_S  min age (seconds) before a stale
#                                     <gitdir>/gc.log is reaped by the
#                                     gc-hygiene step (default 600)
#         SAFE_PULL_STASH_ARCHIVE     patch archive dir for dropped
#                                     stashes (default:
#                                     ~/.local/share/chaba-stash-archive)
#         SAFE_PULL_BOARD_LOCK        board write flock to hold across
#                                     the pull (default
#                                     /tmp/board-api.lock; empty disables)
#         SAFE_PULL_RENDER_LOCK       board render flock held across the
#                                     pull so no render snapshots a
#                                     mid-stash tree (default
#                                     /tmp/board-render.lock; empty
#                                     disables)
#         SAFE_PULL_BOARD_LOCK_WAIT_S max seconds to wait for the board
#                                     lock before pulling anyway (60)
#         SAFE_PULL_NO_REBASE         =1 skips pull --rebase and goes
#                                     straight to the one-shot merge
#                                     (merge-fallback path; testing knob)
# Exit:   0 = HEAD now contains upstream (or pull not needed);
#         1 = needs manual resolution; 2 = not a repo.
set -uo pipefail

# Never block on a credential/host-key prompt — an unattended pull that
# hangs here stalls every caller (chaba-repo-sync.timer, repo-sync-recover,
# dispatch close-out). Fail fast instead; callers surface the error.
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes -o ConnectTimeout=15}"

REPO="${1:-$PWD}"
REPO_OK=0
RECONCILE="$REPO/scripts/board/reconcile-local-conflicts.py"

# Post-pull/step reconcile: fold each card .local-conflict-* file back
# into its canonical card (the board write that raced the rebase).
# Runs under a trap so aborted rebases still reconcile the conflict
# files their resolved steps produced. Best-effort: a reconcile
# failure never fails the pull — the conflict file stays and the card
# is flagged in review (card kanban-local-conflict-reconciler).
# Children MUST NOT inherit the board lock fds (SAFE_PULL_LOCK_FD /
# SAFE_PULL_RENDER_FD): an inherited fd keeps the flock held even after
# this script exits, so a backgrounded helper (git gc --auto, an ssh
# ControlPersist) would stall every board-api writer behind a dead lock
# — the 2026-11-17 convoy listed render/dispatch pids as lock holders
# for exactly this reason. `nf` runs its argument in a subshell with
# both fds closed.
nf() {
  ( [ -n "${SAFE_PULL_LOCK_FD:-}" ] \
      && exec {SAFE_PULL_LOCK_FD}>&- || true
    [ -n "${SAFE_PULL_RENDER_FD:-}" ] \
      && exec {SAFE_PULL_RENDER_FD}>&- || true
    "$@" )
}

_post_pull_reconcile() {
  [ "$REPO_OK" = 1 ] && [ -f "$RECONCILE" ] || return 0
  # BOARD_LOCK_HELD tells reconcile it already runs under the parent's
  # flock — its own LOCK_EX open would self-deadlock (2026-10-22).
  RECONCILE_LOCK_HELD=${BOARD_LOCK_HELD:-} nf python3 "$RECONCILE" "$REPO" \
    || true
}
trap _post_pull_reconcile EXIT

cd "$REPO" 2>/dev/null || { echo "git-safe-pull: no repo $REPO" >&2; exit 2; }
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || {
  echo "git-safe-pull: $REPO is not a git worktree" >&2; exit 2; }
REPO_OK=1

TS="$(date '+%Y%m%d-%H%M%S')"

# Serialize concurrent safe-pulls per checkout (card
# idc03-served-checkout-stuck-rebase, OPS-0088): kanban-commit and
# chaba-repo-sync both fire around :00 — two pulls racing is how the
# phantom rebase-merge below was born. Wait up to 4min (chaba-repo-sync's
# TimeoutStartSec is 300s), then proceed anyway so a wedged holder
# cannot stall the lane forever.
GITDIR_ABS="$(git rev-parse --absolute-git-dir 2>/dev/null \
  || git rev-parse --git-dir)"
if command -v flock >/dev/null 2>&1; then
  { exec {SAFE_PULL_SELF_FD}>>"$GITDIR_ABS/safe-pull.lock"; } 2>/dev/null \
    || SAFE_PULL_SELF_FD=""
  if [ -n "$SAFE_PULL_SELF_FD" ]; then
    flock -w "${SAFE_PULL_SELF_LOCK_WAIT_S:-240}" "$SAFE_PULL_SELF_FD" \
      || echo "git-safe-pull: self lock held >${SAFE_PULL_SELF_LOCK_WAIT_S:-240}s — proceeding anyway" >&2
  fi
fi

# Phantom rebase-state guard (OPS-0088): a pull killed after autostash
# creation but before the state files leaves .git/rebase-merge holding
# ONLY `autostash` — git then reports "rebasing" forever and
# kanban-commit refuses every tick. A real rebase-merge always has
# onto/head-name, a real rebase-apply always has next/last; a dir with
# none of those never started. Move it aside (evidence kept inside .git)
# instead of refusing forever.
for _st in rebase-merge rebase-apply; do
  if [ -d "$GITDIR_ABS/$_st" ] \
     && [ ! -f "$GITDIR_ABS/$_st/onto" ] \
     && [ ! -f "$GITDIR_ABS/$_st/head-name" ] \
     && [ ! -f "$GITDIR_ABS/$_st/next" ] \
     && [ ! -f "$GITDIR_ABS/$_st/last" ]; then
    mv "$GITDIR_ABS/$_st" "$GITDIR_ABS/${_st}.phantom-$TS" \
      && echo "git-safe-pull: cleared phantom $_st state -> ${_st}.phantom-$TS" >&2
  fi
done

# Stale index.lock reaper (card git-safe-pull-stale-index-lock-reaper,
# OPS-3549, incident 2026-12-25→28 on tony-dell mirror): a git process
# killed mid-index-write leaves <gitdir>/index.lock behind — an O_EXCL
# create file that makes EVERY subsequent git op fail with "Unable to
# create index.lock". git pull --rebase --autostash dies at
# "Cannot autostash", the checkout silently drifts (12,782 commits in
# 3 days) while every sync reports failure. index.lock is held only
# for the duration of an index write — seconds, never hours — so a
# lock older than the threshold is definitionally stale. Rename aside
# (evidence kept), never delete; younger locks are left alone.
_ILOCK_MIN_AGE="${SAFE_PULL_INDEX_LOCK_MIN_AGE_S:-3600}"
if [ -f "$GITDIR_ABS/index.lock" ]; then
  _ilock_age=$(( $(date +%s) - $(stat -c %Y "$GITDIR_ABS/index.lock" 2>/dev/null || echo 0) ))
  if [ "$_ilock_age" -gt "$_ILOCK_MIN_AGE" ]; then
    mv "$GITDIR_ABS/index.lock" "$GITDIR_ABS/index.lock.reaped-$TS" \
      && echo "git-safe-pull: reaped stale index.lock (age ${_ilock_age}s > ${_ILOCK_MIN_AGE}s) -> index.lock.reaped-$TS" >&2
  fi
fi

# Upstream-wins set = PRODUCER-OWNED paths only (OPS-2018, 2026-12-07).
# The old ^docs/ssot/ blanket silently dropped hand-edited SSOT source
# on rebase races — it ate the data-census manifest entry (OPS-1989)
# and job entries before jobs-union existed. Hand-edited files
# (ssot.*.yml, infrastructure/, apps/, decisions/, *.md rules) now get
# normal merge semantics: a same-file-both-sides race is a VISIBLE
# conflict (merge fallback aborts, .local-conflict-* preserved,
# reconcile flags the alert card) instead of silent loss. Low churn on
# those files makes stalls rare; jobs-union/card-union drivers cover
# the two hot append-mostly YAMLs. kanban/cards/ stays upstream-wins
# as last-resort pressure valve behind the card-union driver — a
# pathological card conflict must not stall every checkout's pull.
# ansible/inventory/**/vault*.yml joins the set (card
# vault-yml-multi-writer-conflict-secrets-c36908, incident 2026-12-22):
# ansible-vault re-encrypts the whole file per write, so ANY concurrent
# vault.yml change — the hourly secrets-vault-sync rotating-vars commit
# vs an ad-hoc vault edit — is a guaranteed whole-file conflict that
# wedged tony-dell's exec checkout ~4.5h (chaba-repo-sync failing every
# 15min). Vault content is a producer-owned snapshot of live secrets —
# secrets-vault-sync rewrites rotating vars from ~/.config/secrets every
# run — so upstream-wins is semantically safe: the local side is kept as
# a .local-conflict-* sidecar and the next sync regenerates fresher
# values anyway. Deliberate vault edits still land via dispatch->master
# merges upstream; only same-window races auto-resolve.
GENERATED_RE="${SAFE_PULL_GENERATED_RE:-^docs/ssot/generated/|^docs/ssot/jobs/|^docs/ssot/focus-inbox/|^docs/ssot/kanban/cards/|^docs/ssot/kanban/\.render-state|^reports/SSOT_OPTIMIZATION_WARNINGS\.json$|^stacks/web/public/apps/ha/ssot\.ui\.ha\.yml$|^ansible/inventory/.*/vault[^/]*\.yml$}"
GC_DAYS="${SAFE_PULL_AUTOSTASH_GC_DAYS:-7}"
ARCHIVE_DIR="${SAFE_PULL_STASH_ARCHIVE:-$HOME/.local/share/chaba-stash-archive}"

if [ -n "${SAFE_PULL_UPSTREAM:-}" ]; then
  UPSTREAM="$SAFE_PULL_UPSTREAM"
else
  UPSTREAM="$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' \
    2>/dev/null || echo origin/master)"
fi
REMOTE="${UPSTREAM%%/*}"
REF="${UPSTREAM#*/}"
[ "$REF" = "$REMOTE" ] && REF=""   # upstream without slash (unlikely)

FETCH_FAILED=""
git fetch -q "$REMOTE" ${REF:+"$REF"} >/dev/null 2>&1 \
  || git fetch -q "$REMOTE" >/dev/null 2>&1 || FETCH_FAILED=1

_aside() { # preserve an untracked blocker under a collision suffix
  local p="$1" dest="${1}.local-${TS}"
  mv -- "$p" "$dest" \
    && echo "git-safe-pull: untracked $p collides with upstream — moved to $dest" >&2
}

# Resolve untracked paths that incoming upstream changes would overwrite.
# A directory at a leading prefix never blocks; a file at any prefix does,
# and a directory at the full path blocks when upstream adds a file there.
#
# Batched lookup (2026-12-07, tony-macbook repo-sync wedge): the per-path
# ancestor walk used to spawn `git ls-files` at every level — with an
# ~800-commit backlog (~41k incoming paths) that is ~10^5 git spawns and
# never finishes inside TimeoutStartSec=300, so the checkout fell further
# behind every cycle. The untracked set is now read ONCE into an
# associative array (every untracked file, ignored included — same
# conservative coverage as the old ls-files --error-unmatch checks) and
# ancestor checks are pure shell lookups.
_resolve_untracked_collisions() {
  git rev-parse --verify -q "$UPSTREAM" >/dev/null 2>&1 || return 0
  local p check entry
  local -A untracked_files=()
  while IFS= read -r -d '' entry; do
    untracked_files["$entry"]=1
  done < <(git ls-files -o -z 2>/dev/null)

  [ "${#untracked_files[@]}" -eq 0 ] && return 0

  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if [ -n "${untracked_files[$p]:-}" ]; then
      if git show "$UPSTREAM:$p" 2>/dev/null | cmp -s - "$p"; then
        rm -- "$p"   # identical — upstream wins, nothing lost
      else
        _aside "$p"
      fi
      continue
    fi
    if [ -d "$p" ] && [ -z "$(git ls-files -- "$p" | head -1)" ]; then
      # dir where upstream adds a file, holding no tracked files — the
      # whole dir can move aside (a dir at a shorter prefix never blocks)
      _aside "$p"
      continue
    fi
    # untracked FILE at an ancestor prefix blocks (upstream needs a dir
    # there); dirs at prefixes never block — checkout merges into them
    check="$p"
    while [[ "$check" == */* ]]; do
      check="${check%/*}"
      if [ -n "${untracked_files[$check]:-}" ]; then
        _aside "$check"
      fi
    done
  done < <(git diff --name-only --no-renames "HEAD...$UPSTREAM" 2>/dev/null)
}

_rebase_in_progress() {
  # git-path is worktree-aware — `.git/rebase-merge` misses linked
  # worktrees where .git is a file, not a directory.
  local gd
  gd="$(git rev-parse --git-dir 2>/dev/null)" || return 1
  [ -d "$gd/rebase-merge" ] || [ -d "$gd/rebase-apply" ]
}

# Returns 0 when all unmerged paths were generated (resolved upstream-wins).
_resolve_generated_conflicts() {
  local p bad=0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if [[ "$p" =~ $GENERATED_RE ]]; then
      # stage 3 = the local commit being replayed — preserve it aside.
      # Same path can conflict in several rebase steps inside one $TS
      # second; suffix rather than overwrite a preserved side.
      local dest="$p.local-conflict-$TS" n=1
      while [ -e "$dest" ]; do
        n=$((n + 1)); dest="$p.local-conflict-$TS-$n"
      done
      git show ":3:$p" > "$dest" 2>/dev/null || true
      if git checkout --ours -- "$p" 2>/dev/null; then
        git add -- "$p"
      else
        # upstream deleted the file — accept the deletion
        git rm -qf -- "$p" 2>/dev/null || git add -- "$p" 2>/dev/null || true
      fi
    else
      echo "git-safe-pull: conflict outside generated paths: $p" >&2
      bad=1
    fi
  done < <(git diff --name-only --diff-filter=U 2>/dev/null)
  return $bad
}

# Patch-archive a stash entry before dropping it — the safety net the
# manual GC used (patches in ~/.local/share/chaba-stash-archive/).
# Prints the path on success; non-zero when the archive could not be
# written (the caller decides whether the drop is still safe).
_archive_stash() {
  local ref="$1" why="$2" sha ts name dest
  sha="$(git rev-parse -q --verify "$ref" 2>/dev/null)" || return 1
  ts="$(git show -s --format=%cd --date=format:%Y%m%d-%H%M%S "$ref" 2>/dev/null)"
  name="$(echo "$ref" | tr -c 'A-Za-z0-9' '-')"
  dest="$ARCHIVE_DIR/${ts:-unknown}-${name}-${sha:0:8}-${why}.patch"
  mkdir -p "$ARCHIVE_DIR" 2>/dev/null || return 1
  {
    echo "# archived $(date '+%Y-%m-%d %H:%M:%S') on $(hostname 2>/dev/null) — $why"
    echo "# $ref: $(git show -s --format=%s "$ref" 2>/dev/null)"
    git stash show -p "$ref"
  } > "$dest" 2>/dev/null || { rm -f "$dest"; return 1; }
  echo "git-safe-pull: archived $ref -> $dest" >&2
}

# Drop the retained autostash when its pop conflicts all resolved to
# HEAD: contested hunks were superseded upstream-wins and clean hunks
# are already in the worktree, so the entry only feeds the resurrection
# pile. Archive first, then drop — but only when stash@{0} is the entry
# this pull created (a pre-existing or named stash is left alone).
_drop_resolved_autostash() {
  local sha msg
  sha="$(git rev-parse -q --verify 'stash@{0}' 2>/dev/null)" || return 0
  [ "$sha" != "$PRE_STASH_SHA" ] || return 0
  msg="$(git stash list | head -1)"; msg="${msg#*: }"
  case "$msg" in
    *autostash*|*"Auto stash"*) ;;
    *) return 0 ;;
  esac
  _archive_stash 'stash@{0}' "resolved-pop" || true
  git stash drop -q 'stash@{0}' \
    && echo "git-safe-pull: dropped autostash ${sha:0:8} — pop conflicts all resolved to HEAD, entry superseded" >&2
}

# Periodic GC — the retained-autostash pile is the reservoir the card
# resurrection waves drew from (card safe-pull-autostash-resurrection).
# Autostash entries older than GC_DAYS are past their recovery window:
# archive the patch, then drop. Drops run highest-index-first so live
# stash@{n} numbering never shifts under a pending target.
_gc_autostash() {
  [ "${GC_DAYS:-0}" -gt 0 ] 2>/dev/null || return 0
  local cutoff=$(( $(date +%s) - GC_DAYS * 86400 ))
  local drops=() gd ct sha gs
  while read -r gd ct sha gs; do
    [ -n "$gd" ] || continue
    case "$gs" in
      *autostash*|*"Auto stash"*) ;;
      *) continue ;;
    esac
    [ "$ct" -lt "$cutoff" ] 2>/dev/null || continue
    drops+=("$gd|$ct")
  done < <(git stash list --format='%gd %ct %H %gs' 2>/dev/null)
  local i ref ago
  for (( i=${#drops[@]}-1; i>=0; i-- )); do
    ref="${drops[$i]%%|*}"
    ago="${drops[$i]#*|}"
    _archive_stash "$ref" "gc" \
      || { echo "git-safe-pull: GC skipped $ref — archive failed" >&2; continue; }
    git stash drop -q "$ref" \
      && echo "git-safe-pull: GC'd $ref — autostash older than ${GC_DAYS}d ($(date -d "@$ago" '+%Y-%m-%d' 2>/dev/null))" >&2
  done
}

# Resolve one autostash-pop conflicted path to HEAD: preserve the stash
# side (stage 3 = the autostash copy of the dirty write, stage 2 as
# fallback) as <path>.local-conflict-<ts>, then reset the worktree file
# to HEAD so it can never carry <<<<<<< markers — live code executed by
# systemd jobs must stay syntactically valid (card
# exec-sync-autostash-conflict-codefile, incident 2026-11-09). Same path
# can conflict repeatedly inside one $TS second; suffix rather than
# overwrite a preserved side.
_pop_resolve_to_head() {
  local p="$1" dest n
  dest="$p.local-conflict-$TS"; n=1
  while [ -e "$dest" ]; do
    n=$((n + 1)); dest="$p.local-conflict-$TS-$n"
  done
  git show ":3:$p" > "$dest" 2>/dev/null \
    || git show ":2:$p" > "$dest" 2>/dev/null \
    || rm -f "$dest"
  if git checkout HEAD -- "$p" 2>/dev/null; then
    git reset -q HEAD -- "$p" 2>/dev/null || true
  else
    # upstream deleted the path — accept the deletion
    git rm -qf -- "$p" 2>/dev/null || true
  fi
}

# True while the autostash entry this pull created is still retained —
# i.e. its pop could not be fully resolved (conflict leftovers, an
# untracked-restore failure, or an aborted rebase that never popped).
# The dirty changes it holds still need a human: `git stash show -p` /
# `git stash pop` after review, or the .local-conflict-* sidecars.
_autostash_pending() {
  local sha msg
  sha="$(git rev-parse -q --verify 'stash@{0}' 2>/dev/null)" || return 1
  [ -n "$PRE_STASH_SHA" ] && [ "$sha" = "$PRE_STASH_SHA" ] && return 1
  msg="$(git stash list | head -1)"; msg="${msg#*: }"
  case "$msg" in
    *autostash*|*"Auto stash"*) return 0 ;;
    *) return 1 ;;
  esac
}

_resolve_autostash_pop() {
  # A failed autostash pop leaves unmerged entries + a retained stash.
  # Every contested path resolves to HEAD via _pop_resolve_to_head —
  # generated paths upstream-wins as before, and the stash side is
  # preserved as a .local-conflict-<ts> sidecar. Card YAMLs rely on that
  # sidecar so the EXIT-trap reconcile-local-conflicts.py merges the
  # raced board write back semantically (comms union, action per-key
  # newer-wins) instead of silently dropping it
  # (card board-api-queue-write-verify-lost-race-f85f2f — the OPS-0200
  # 'queued' answers that never persisted action.status=queued).
  # NON-generated paths used to be "kept for manual merge" — which left
  # <<<<<<< markers in live code that systemd jobs execute
  # (exec-sync-autostash-conflict-codefile). They now get the same
  # HEAD-resolution + sidecar, but still flag bad=1: the displaced
  # local edit needs human review, so the run must fail loudly.
  local p bad=0 saw=0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    saw=1
    _pop_resolve_to_head "$p"
    if [[ ! "$p" =~ $GENERATED_RE ]]; then
      echo "git-safe-pull: autostash pop conflict on non-generated path $p resolved to HEAD — local side kept as .local-conflict-*, manual merge may be needed" >&2
      bad=1
    fi
  done < <(git diff --name-only --diff-filter=U 2>/dev/null)
  if [ $bad -eq 1 ]; then
    git stash list | head -1 >&2
  elif [ $saw -eq 1 ] \
       && [ -z "$(git diff --name-only --diff-filter=U 2>/dev/null)" ]; then
    _drop_resolved_autostash
  fi
  return $bad
}

# Arm the card-union merge driver: a card that diverged semantically on
# both sides used to stall the rebase at every replayed step until the
# 25-step guard aborted and the sweep deadlocked (incident 2026-10-23 —
# 275 commits unpushed for ~6h). With the driver bound, card content
# conflicts union-merge inline via merge_cards (comms union, requests by
# id, scalars won by newer `updated`). Config is per-clone, so this
# self-arms on every run; info/attributes carries the binding even while
# replaying commits whose trees predate the committed .gitattributes.
_arm_card_union_driver() {
  # Prefer the target repo's copy; fall back to the copy next to this
  # script so a checkout that has not yet pulled merge-card-yaml.py
  # still arms the driver (bootstrap).
  local drv="$REPO/scripts/board/merge-card-yaml.py" selfdir
  if [ ! -f "$drv" ]; then
    selfdir="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
    drv="$selfdir/board/merge-card-yaml.py"
  fi
  [ -f "$drv" ] && command -v python3 >/dev/null 2>&1 || return 0
  local want="python3 $drv %O %A %B"
  [ "$(git config merge.card-union.driver 2>/dev/null)" = "$want" ] \
    || git config merge.card-union.driver "$want"
  local gd line
  gd="$(git rev-parse --git-dir 2>/dev/null)" || return 0
  line='docs/ssot/kanban/cards/*.yml merge=card-union'
  mkdir -p "$gd/info" 2>/dev/null || return 0
  grep -qxF "$line" "$gd/info/attributes" 2>/dev/null \
    || echo "$line" >> "$gd/info/attributes"
  # card-history archives share the card union rules (KNB-0083)
  line='docs/ssot/kanban/card-archive/*.yml merge=card-union'
  grep -qxF "$line" "$gd/info/attributes" 2>/dev/null \
    || echo "$line" >> "$gd/info/attributes"

  # jobs-union driver: ssot.jobs.yml is hand-edited source inside
  # GENERATED_RE — raced appends were silently upstream-wins'd
  # (OPS-1989). Union job entries by (id, host); real divergence still
  # conflicts. Same self-arm/bootstrap pattern as card-union.
  local jdrv="$REPO/scripts/merge-jobs-yaml.py"
  [ -f "$jdrv" ] || {
    selfdir="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
    jdrv="$selfdir/merge-jobs-yaml.py"
  }
  [ -f "$jdrv" ] && command -v python3 >/dev/null 2>&1 || return 0
  want="python3 $jdrv %O %A %B"
  [ "$(git config merge.jobs-union.driver 2>/dev/null)" = "$want" ] \
    || git config merge.jobs-union.driver "$want"
  line='docs/ssot/infrastructure/ssot.jobs.yml merge=jobs-union'
  grep -qxF "$line" "$gd/info/attributes" 2>/dev/null \
    || echo "$line" >> "$gd/info/attributes"
}

# Rebase could not complete (e.g. >25 conflicted steps replaying a large
# divergence — the 2026-10-23 deadlock). A single merge has ONE conflict
# point no matter how many commits diverged: card files union-merge via
# the card-union driver, other generated paths resolve upstream-wins.
# Mid-merge "ours" is the LOCAL branch and "theirs" is upstream — the
# reverse of mid-rebase — so upstream-wins here means --theirs and the
# preserved local side is stage 2. Conflicts outside generated paths
# abort and keep the exit-1 contract.
_merge_fallback() {
  local why="$1" gd p bad=0
  git rev-parse --verify -q "$UPSTREAM" >/dev/null 2>&1 || return 1
  git merge-base --is-ancestor "$UPSTREAM" HEAD 2>/dev/null && return 0
  [ -n "$(git rev-list -1 "HEAD..$UPSTREAM" 2>/dev/null)" ] || return 0
  echo "git-safe-pull: rebase failed ($why) — merging $UPSTREAM instead" >&2
  if ! git -c user.name="kanban-bot" \
         -c user.email="kanban-bot@chaba.local" \
         merge --no-edit "$UPSTREAM" >/dev/null 2>&1; then
    gd="$(git rev-parse --git-dir)"
    if [ ! -f "$gd/MERGE_HEAD" ]; then
      echo "git-safe-pull: merge refused before conflict stage (dirty tree?)" >&2
      return 1
    fi
    while IFS= read -r p; do
      [ -n "$p" ] || continue
      if [[ "$p" =~ $GENERATED_RE ]]; then
        local dest="$p.local-conflict-$TS" n=1
        while [ -e "$dest" ]; do
          n=$((n + 1)); dest="$p.local-conflict-$TS-$n"
        done
        git show ":2:$p" > "$dest" 2>/dev/null || true
        if git checkout --theirs -- "$p" 2>/dev/null; then
          git add -- "$p"
        else
          git rm -qf -- "$p" 2>/dev/null || git add -- "$p" 2>/dev/null || true
        fi
      else
        echo "git-safe-pull: merge fallback conflict outside generated paths: $p" >&2
        bad=1
      fi
    done < <(git diff --name-only --diff-filter=U 2>/dev/null)
    if [ $bad -eq 1 ]; then
      git merge --abort >/dev/null 2>&1
      return 1
    fi
    GIT_EDITOR=true git -c user.name="kanban-bot" \
      -c user.email="kanban-bot@chaba.local" \
      commit --no-edit -q >/dev/null 2>&1 \
      || { git merge --abort >/dev/null 2>&1; return 1; }
  fi
  if git merge-base --is-ancestor "$UPSTREAM" HEAD 2>/dev/null; then
    echo "git-safe-pull: merged $UPSTREAM (rebase fallback: $why)" >&2
    return 0
  fi
  echo "git-safe-pull: merge fallback did not converge" >&2
  return 1
}

# No-op fast path (2026-11-07 wedge): when upstream is already an
# ancestor of HEAD, a pull would only autostash + pop for no benefit —
# and the board lock would sit held across the whole mutating phase for
# nothing, stalling board-api writers behind routine ticks. Skip the
# phase entirely then; the EXIT-trap reconcile and the stash GC still
# run below (reconcile self-locks when it has work). A still-open
# rebase or the NO_REBASE test knob always needs the phase.
_pull_needed() {
  _rebase_in_progress && return 0
  [ "${SAFE_PULL_NO_REBASE:-0}" = "1" ] && return 0
  git rev-parse --verify -q "$UPSTREAM" >/dev/null 2>&1 || return 0
  ! git merge-base --is-ancestor "$UPSTREAM" HEAD 2>/dev/null
}

# Hold the board write flock for the whole worktree-mutating phase —
# untracked-collision resolution, pull --rebase --autostash, pop
# resolution, column guard, and the exit-trap reconcile. board-api.py
# holds the same flock across its card read-modify-write, and its
# post-lock commit worker probes it and defers while it is held — so a
# queued commit can't land mid-autostash and a card write's file
# content is already atomic on disk before the pull stashes (the
# window that ate board writes,
# board-api-writes-eaten-by-autostash-pops-515009). The fd stays open
# until exit, which also covers the EXIT-trap reconcile. Bounded wait:
# a wedged board-api must not deadlock convergence — log and proceed.
_pull_phase() {
# Render flock FIRST (lock order: render -> board, same as
# board-render-guard's render->card sequence — the reverse order here
# would deadlock with it until the -w timeouts). Held across
# pull+rebase+autostash+pop so neither board-api's async render nor the
# 60s chaba-board-render tick can snapshot the tree while autostash has
# card files stashed — that mid-pull render wrote a regressed cards.json
# (queued cards visibly vanished, OPS-1107).
RENDER_LOCK="${SAFE_PULL_RENDER_LOCK-/tmp/board-render.lock}"
BOARD_LOCK="${SAFE_PULL_BOARD_LOCK-/tmp/board-api.lock}"
# Lock scoping (OPS-1314, 2026-11-16 incident): board-api declares the
# checkout the locks protect in <board-lock>.repo (written at service
# start). A pull of a DIFFERENT checkout — e.g. the exec tree on the
# board host, synced by chaba-repo-sync — holding these shared locks
# stalls every API write AND every board render for the whole pull
# phase for zero protection: the autostash/render window the locks guard
# lives in the served tree, not this one. The render flock gets the same
# skip — it protects the same served checkout's render snapshot, so a
# foreign pull has no business queueing behind it (2026-11-17 convoy:
# exec-checkout safe-pull waited >60s on board-render.lock while
# board-api writes piled up behind it). Absent/empty sentinel -> hold
# both (conservative, pre-sentinel behavior).
if [ -n "$BOARD_LOCK" ] && [ -f "$BOARD_LOCK.repo" ]; then
  _api_repo="$(head -1 "$BOARD_LOCK.repo" 2>/dev/null || true)"
  _repo_real="$(cd "$REPO" 2>/dev/null && pwd -P || echo "$REPO")"
  if [ -n "$_api_repo" ] && [ "$_api_repo" != "$_repo_real" ]; then
    echo "git-safe-pull: board locks protect $_api_repo — pull of $REPO skips them" >&2
    RENDER_LOCK=""
    BOARD_LOCK=""
  fi
fi
SAFE_PULL_RENDER_FD=""
if [ -n "$RENDER_LOCK" ] && command -v flock >/dev/null 2>&1; then
  { exec {SAFE_PULL_RENDER_FD}>"$RENDER_LOCK"; } 2>/dev/null \
    || SAFE_PULL_RENDER_FD=""
  if [ -n "$SAFE_PULL_RENDER_FD" ]; then
    if ! flock -w "${SAFE_PULL_BOARD_LOCK_WAIT_S:-60}" \
      "$SAFE_PULL_RENDER_FD" 2>/dev/null; then
      echo "git-safe-pull: render lock $RENDER_LOCK held >${SAFE_PULL_BOARD_LOCK_WAIT_S:-60}s — pulling anyway" >&2
    fi
  fi
fi

SAFE_PULL_LOCK_FD=""
if [ -n "$BOARD_LOCK" ] && command -v flock >/dev/null 2>&1; then
  # Brace group: a bare `exec {fd}>file 2>/dev/null` would redirect the
  # whole script's stderr to /dev/null for the rest of the run — every
  # diagnostic below ("pulling anyway", collision moves, resolution
  # failures) would be invisible (caught by test-kanban-commit.sh G).
  { exec {SAFE_PULL_LOCK_FD}>"$BOARD_LOCK"; } 2>/dev/null \
    || SAFE_PULL_LOCK_FD=""
  if [ -n "$SAFE_PULL_LOCK_FD" ]; then
    _lw_t0=$SECONDS
    if flock -w "${SAFE_PULL_BOARD_LOCK_WAIT_S:-60}" "$SAFE_PULL_LOCK_FD" \
      2>/dev/null; then
      BOARD_LOCK_HELD=1
      [ $((SECONDS - _lw_t0)) -ge 5 ] \
        && echo "git-safe-pull: board lock acquired after $((SECONDS - _lw_t0))s wait" >&2
    else
      echo "git-safe-pull: board lock $BOARD_LOCK held >${SAFE_PULL_BOARD_LOCK_WAIT_S:-60}s — pulling anyway" >&2
    fi
  fi
fi

nf _arm_card_union_driver
nf _resolve_untracked_collisions

# Snapshot the stash tip pre-pull so post-pop code can tell the entry
# this pull's autostash created from pre-existing stashes.
PRE_STASH_SHA="$(nf git rev-parse -q --verify refs/stash 2>/dev/null || true)"

rebase_failed=""
if [ "${SAFE_PULL_NO_REBASE:-0}" != "1" ]; then
  nf git pull --rebase --autostash "$REMOTE" ${REF:+"$REF"} \
    >/dev/null 2>&1 || true

  guard=0
  while _rebase_in_progress; do
    guard=$((guard + 1))
    if [ $guard -gt 25 ]; then
      nf git rebase --abort >/dev/null 2>&1
      echo "git-safe-pull: too many conflicted steps — aborted" >&2
      rebase_failed="too many conflicted steps"
      break
    fi
    if [ -n "$(nf git diff --name-only --diff-filter=U 2>/dev/null)" ]; then
      if ! nf _resolve_generated_conflicts; then
        nf git rebase --abort >/dev/null 2>&1
        rebase_failed="conflict outside generated paths"
        break
      fi
      GIT_EDITOR=true nf git rebase --continue >/dev/null 2>&1 \
        || { nf git rebase --abort >/dev/null 2>&1; \
             rebase_failed="rebase --continue failed"; break; }
    else
      # resolved or empty step — continue; if the commit became empty, skip it
      GIT_EDITOR=true nf git rebase --continue >/dev/null 2>&1 \
        || nf git rebase --skip >/dev/null 2>&1 \
        || { nf git rebase --abort >/dev/null 2>&1; \
             rebase_failed="rebase --continue/--skip failed"; break; }
    fi
  done
fi

PULL_NEEDS_MANUAL=""
nf _resolve_autostash_pop || PULL_NEEDS_MANUAL=1

# Deadlock breaker (incident 2026-10-23): when the rebase could not
# complete — most commonly >25 conflicted steps replaying a big
# divergence on a card that differed on both sides — merge upstream in
# one shot instead of re-aborting every tick forever.
if [ -n "$rebase_failed" ] || [ "${SAFE_PULL_NO_REBASE:-0}" = "1" ]; then
  nf _merge_fallback "${rebase_failed:-rebase skipped}" || exit 1
fi

# A retained autostash means the pop never fully applied — the dirty
# changes it holds still need a human even when the pull converged
# (aborted rebase, untracked-restore failure, or a non-generated pop
# conflict resolved to HEAD above). Fail the run so the sync timer
# surfaces it instead of reporting success on manual-merge debt
# (exec-sync-autostash-conflict-codefile).
nf _autostash_pending && PULL_NEEDS_MANUAL=1

# Autostash pops merge cleanly even when they shouldn't — the stash's
# stale card `column:` fields re-apply over the rebased tree while newer
# comms land at the bottom (resurrection waves, card
# git-autostash-column-guard). HEAD's committed column wins; everything
# else the pop merged stays.
COLGUARD="$REPO/scripts/board/card-column-guard.py"
[ -f "$COLGUARD" ] && nf python3 "$COLGUARD" "$REPO" || true
}

if _pull_needed; then
  _pp_t0=$SECONDS
  _pull_phase
  # Journal-side hold measurement (OPS-1314): the board lock stays held
  # for this whole phase — log its duration so write-latency stalls have
  # a measurable counterpart in the unit log.
  [ $((SECONDS - _pp_t0)) -ge 5 ] \
    && echo "git-safe-pull: pull phase took $((SECONDS - _pp_t0))s${BOARD_LOCK_HELD:+ — board lock held throughout}" >&2
elif [ -n "${FETCH_FAILED:-}" ]; then
  # The stale local upstream ref passing the ancestor check is what makes
  # a dead fetch look like "nothing to do" — exec checkouts sat 4.75h
  # behind during the 2026-11-12 egress outage while every hourly run
  # printed the skip line and exited 0 (card tony-omen-chaba-repo-sync-
  # silently-stale). Exit non-zero so the timer-alert surface sees it.
  UP_TS="$(git reflog show -1 --format=%cd --date=iso "$UPSTREAM" \
           2>/dev/null || echo "never fetched")"
  echo "git-safe-pull: fetch failed — cannot confirm $UPSTREAM (last ref update $UP_TS); checkout may be silently drifting" >&2
  exit 1
else
  echo "git-safe-pull: upstream already in HEAD — skipped board lock + pull phase" >&2
fi

# Every pull doubles as the periodic GC tick — dell's kanban-commit.timer
# runs this every ~15min, satellites hit it through git-safe-push. Stash
# refs only, never touches the worktree or board files — safe outside
# the board lock and on no-op ticks.
nf _gc_autostash

# GC hygiene (card git-reflog-pruned-commits-warning-storm-idc03,
# incident 2026-12-18→22 on idc03 served checkout): a failed
# `git gc --auto` leaves <gitdir>/gc.log behind and git then refuses
# ALL automatic cleanup until the file is removed by hand — auto-gc
# was silently disabled for ~4 days while every git op printed
# "reflog ... references pruned commits" (~14k journal lines/day
# shipped to host-logs). Every pull doubles as the watchdog:
#   1. reap gc.log files older than SAFE_PULL_GCLOG_MIN_AGE_S
#      (default 600s — old enough that no in-flight gc owns it),
#      renamed aside rather than deleted so the failure text survives.
#   2. heal reflogs that reference pruned commits via
#      scripts/ops/git-reflog-prune-missing.py — drops ONLY the
#      dangling entries. `git reflog expire --expire-unreachable`
#      cannot see missing objects (verified git 2.43) and
#      `expire=now` burns the whole recovery reflog (the interim
#      fix's disclosed tradeoff); the script removes just the bad
#      lines. Reaps are loud on stderr -> journal -> host-logs.
_gc_hygiene() {
  local gd common gl now min_age="${SAFE_PULL_GCLOG_MIN_AGE_S:-600}"
  gd="$GITDIR_ABS"
  common="$(git rev-parse --path-format=absolute --git-common-dir \
            2>/dev/null || true)"
  now="$(date +%s)"
  for gl in "$gd/gc.log" ${common:+"$common/gc.log"}; do
    [ -f "$gl" ] || continue
    [ $((now - $(stat -c %Y "$gl" 2>/dev/null || echo "$now"))) \
      -ge "$min_age" ] || continue
    echo "git-safe-pull: reaping stale $gl (auto-gc disabled since $(stat -c %y "$gl" 2>/dev/null | cut -d. -f1))" >&2
    mv "$gl" "$gl.reaped-$TS" 2>/dev/null || rm -f "$gl"
  done
  # Prefer the target repo's copy; fall back to the copy next to this
  # script so a checkout that has not yet pulled the healer still runs
  # it (same bootstrap pattern as the merge drivers above).
  local healer="$REPO/scripts/ops/git-reflog-prune-missing.py" selfdir
  if [ ! -f "$healer" ]; then
    selfdir="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
    healer="$selfdir/ops/git-reflog-prune-missing.py"
  fi
  [ -f "$healer" ] && command -v python3 >/dev/null 2>&1 \
    && nf python3 "$healer" "$REPO" || true
}
nf _gc_hygiene

# Runner tooling self-heal (card
# runner-tooling-drift-recurs-installed-ru-3aad1e): the ~/.local/bin
# snapshots (runner-agent, devin-dispatch, ...) are deploy copies that
# used to converge only via manual scp. Every tick now refreshes them
# from the canonical checkout — drift heals within one sync cycle
# instead of waiting for a human. Best-effort: the script no-ops outside
# ~/CascadeProjects/chaba* and never fails the pull.
TOOLS_SYNC="$REPO/scripts/devin/sync-runner-tools.sh"
[ -f "$TOOLS_SYNC" ] && nf bash "$TOOLS_SYNC" "$REPO" || true

# ada-scenario-runner staged copies (card
# ada-scenario-runner-staged-drift-auto-stage, OPS-2067): the
# ~/.local/share deploy copies (suite wrapper, provider gate, chaba_event)
# converged only via a manual install.sh — ac83c56's gate fix sat
# undeployed ~1.5h while the hourly smoke fail-looped. Same self-heal
# shape as sync-runner-tools: stage-sync re-stages from the canonical
# checkout every tick; it no-ops off idc03 (provisioning guard) and on
# non-canonical checkouts (served writer, dispatch worktrees).
STAGE_SYNC="$REPO/stacks/services/ada-scenario-runner/stage-sync.sh"
[ -f "$STAGE_SYNC" ] && nf bash "$STAGE_SYNC" "$REPO" || true

# Success means upstream is now an ancestor of HEAD (or unresolvable).
if git rev-parse --verify -q "$UPSTREAM" >/dev/null 2>&1 \
   && ! git merge-base --is-ancestor "$UPSTREAM" HEAD 2>/dev/null; then
  echo "git-safe-pull: pull did not complete — upstream not in HEAD" >&2
  exit 1
fi
# The tree converged, but the autostash pop displaced local edits that
# still need a human (sidecars under *.local-conflict-*, retained stash
# entry). chaba-repo-sync must report failure here — reporting success
# is what let broken conflict-marker files sit live on exec checkouts.
if [ -n "${PULL_NEEDS_MANUAL:-}" ]; then
  echo "git-safe-pull: autostash pop left changes needing manual merge — worktree resolved to HEAD, local sides preserved as .local-conflict-* / retained stash" >&2
  exit 1
fi
exit 0
