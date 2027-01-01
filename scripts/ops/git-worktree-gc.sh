#!/usr/bin/env bash
# git-worktree-gc.sh — generic stale-worktree garbage collector.
#
# Supersedes clean-dispatch-worktrees.sh (which only matched
# dispatch-wt-*). Iterates `git worktree list` on each repo in
# WT_GC_REPOS, so it catches named session worktrees, detached
# checkouts, and eval artifacts — not just dispatch dirs.
#
# Repo coverage: WT_GC_REPOS unset -> the dispatch-whitelist checkouts
# plus every repo that owns a ~/CascadeProjects/dispatch-wt-* worktree
# (resolved via --git-common-dir), so dispatch churn in non-chaba repos
# (ada-voice, mddb-fork, sunsynk-card, gods-eye-view, ...) is covered
# without a static list rotting. Set WT_GC_REPOS to override entirely.
#
# Safety:
#   - always runs `git worktree prune` first (drops /tmp tombstones)
#   - never touches the main worktree or the caller's own cwd
#   - clean worktrees removed via `git worktree remove`
#   - dirty worktrees older than retention are tarred to
#     $WT_SALVAGE (minus .git) then force-removed — recoverable
#   - salvage artifacts expire after WT_SALVAGE_DAYS
#   - merged fast-path: a CLEAN worktree whose HEAD is already an
#     ancestor of the repo's default branch is removed regardless of
#     age (dispatch-wt-* churn); dirty ones still wait for retention.
#     Squash-merged branches are NOT ancestors -> retention path.
#     Disable with WT_GC_MERGED_FP=0.
#   - pushed fast-path (card disk-remediate-worktree-actuator): a CLEAN
#     dispatch-wt-* worktree whose kanban card reads done/verified AND
#     whose HEAD sha is advertised by `git ls-remote origin` is removed
#     regardless of age — the commits provably live on the remote, so a
#     squash-merge (never an ancestor of default) loses nothing.
#     Disable with WT_GC_PUSHED_FP=0.
#   - generalized pushed fast-path (2027-01-01): the same proof applied
#     to NON-dispatch worktrees (chaba-wt-*, wt-*, named session trees).
#     dispatch-wt-* keeps its stricter card_settled gate; everything else
#     qualifies on clean + inactive + HEAD-on-origin alone — `worktree
#     remove` never deletes the branch ref, so committed work survives
#     even for unmerged branches; only ignored files (node_modules,
#     .venv) are lost, same risk class as the dispatch path. Without this
#     named session trees waited out the full WT_GC_RETAIN_DAYS window.
#     Disable with WT_GC_SESSION_FP=0.
#   - WT_GC_SAFE_ONLY=1 restricts removal to the two proof fast-paths —
#     no age-based clean removal, no dirty salvage. This is the
#     disk-remediate T2 actuator mode: dirty/unmerged trees stay for
#     human escalation.
#
# Env: WT_GC_RETAIN_DAYS=7        (non-dispatch worktrees)
#      WT_GC_DISPATCH_RETAIN_DAYS=3  (dispatch-wt-* only — churn is high,
#                                   merged/pushed fast-paths do the real
#                                   work; retention is the backstop)
#      WT_SALVAGE=~/wt-salvage     WT_SALVAGE_DAYS=30
#      WT_GC_REPOS="..."           WT_GC_MERGED_FP=1  WT_GC_PUSHED_FP=1
#      WT_GC_SAFE_ONLY=0           DRY_RUN=1 to report without removing
#      WT_GC_LIVE_HOURS=24         live-session guard: worktrees that are a
#                                  Devin session's working_directory (or in
#                                  its workspace_dirs) with activity inside
#                                  this window are never removed, and any
#                                  worktree with file activity inside the
#                                  window skips the merged fast-path
set -u
RETAIN="${WT_GC_RETAIN_DAYS:-7}"
DISPATCH_RETAIN="${WT_GC_DISPATCH_RETAIN_DAYS:-3}"
SALVAGE="${WT_SALVAGE:-$HOME/wt-salvage}"
SALVAGE_DAYS="${WT_SALVAGE_DAYS:-30}"
REPOS="${WT_GC_REPOS:-}"
MERGED_FP="${WT_GC_MERGED_FP:-1}"
PUSHED_FP="${WT_GC_PUSHED_FP:-1}"
SAFE_ONLY="${WT_GC_SAFE_ONLY:-0}"
SESSION_FP="${WT_GC_SESSION_FP:-1}"
DRY="${DRY_RUN:-0}"
LIVE_HOURS="${WT_GC_LIVE_HOURS:-24}"
SELF="$(cd "$(dirname "$PWD")" && pwd)/$(basename "$PWD")"
mkdir -p "$SALVAGE"

# --- live-session guard (OPS-3571) ---------------------------------------
# Devin CLI keeps a sessions.db with working_directory + workspace_dirs +
# last_activity_at (unix epoch). A worktree that is (or contains) an active
# session's directory must never be reaped — removing a live session's cwd
# breaks its file tools mid-run. Sessions idle > LIVE_HOURS don't protect.
SESS_DB="$HOME/.local/share/devin/cli/sessions.db"
PROTECT=""
if [ -f "$SESS_DB" ] && command -v sqlite3 >/dev/null 2>&1; then
  cutoff=$(( $(date +%s) - LIVE_HOURS * 3600 ))
  PROTECT=$(sqlite3 "$SESS_DB" "
    SELECT working_directory FROM sessions
     WHERE last_activity_at > $cutoff
    UNION
    SELECT je.value FROM sessions s, json_each(s.workspace_dirs) je
     WHERE s.last_activity_at > $cutoff;" 2>/dev/null | sort -u)
fi

# cheap file-activity probe: any file touched inside the live window?
# bounded by timeout; on timeout we assume ACTIVE (safe side).
worktree_active() { # <wt>
  [ -d "$1" ] || return 1
  timeout 15 find "$1" -xdev \
    \( -name .git -o -name node_modules -o -name target \) -prune -o \
    -type f -newermt "@$(( $(date +%s) - LIVE_HOURS * 3600 ))" \
    -print -quit 2>/dev/null | grep -q .
}

# Card-settled check for the pushed fast-path: the worktree's dispatch
# card (matched by `dispatch/<tid>` / `devin-task-<tid>` in card comms)
# must read column:done or carry action.verified:true. Only repos with a
# kanban dir (chaba) can satisfy this — other repos return 1.
card_settled() { # <repo_root> <tid>
  local repo="$1" tid="$2" cards="$1/docs/ssot/kanban/cards" f hit=""
  [ -d "$cards" ] || return 1
  for f in "$cards"/*.yml "$cards"/archive/*.yml; do
    [ -f "$f" ] || continue
    if grep -qF "dispatch/$tid" "$f" 2>/dev/null \
       || grep -qF "devin-task-$tid" "$f" 2>/dev/null; then
      hit="$f"; break
    fi
  done
  [ -n "$hit" ] || return 1
  awk '
    /^[A-Za-z_]+:/ { inact = ($0 ~ /^action:/) ? 1 : 0 }
    /^column:[[:space:]]*done([[:space:]]|$)/ { done=1 }
    inact && /^  verified:[[:space:]]*true([[:space:]]|$)/ { ver=1 }
    END { exit !(done || ver) }
  ' "$hit"
}

if [ -z "$REPOS" ]; then
  REPOS=$( {
    printf '%s\n' \
      "$HOME/CascadeProjects/chaba" \
      "$HOME/CascadeProjects/ada-voice" \
      "$HOME/CascadeProjects/sunsynk-power-flow-card" \
      "$HOME/CascadeProjects/mddb-fork" \
      "$HOME/gods-eye-view"
    # repos owning dispatch-wt-* trees — covers every dispatch-eligible
    # repo without keeping a second static list in sync
    for wt in "$HOME"/CascadeProjects/dispatch-wt-*; do
      [ -d "$wt" ] || continue
      common=$(git -C "$wt" rev-parse --path-format=absolute \
                 --git-common-dir 2>/dev/null) || continue
      [ -n "$common" ] && dirname "$common"
    done
  } | sort -u | tr '\n' ' ' )
fi

for repo in $REPOS; do
  [ -e "$repo/.git" ] || continue
  git -C "$repo" worktree prune
  # default-branch ref for the merged fast-path (first that resolves)
  base=""
  if [ "$MERGED_FP" = 1 ]; then
    for ref in origin/HEAD origin/master origin/main master main; do
      if git -C "$repo" rev-parse --verify -q "$ref" >/dev/null 2>&1; then
        base="$ref"; break
      fi
    done
  fi
  # pushed fast-path state — resolved lazily on first candidate so repos
  # with no dispatch-wt-* trees never pay the ls-remote round-trip
  lsremote_shas=""
  lsremote_ready=0
  have_cards=0
  [ -d "$repo/docs/ssot/kanban/cards" ] && have_cards=1
  git -C "$repo" worktree list --porcelain | awk '/^worktree/{print $2}' | while read -r wt; do
    [ "$wt" = "$repo" ] && continue                      # main worktree
    [ "$wt" = "$SELF" ] && { echo "SKIP self: $wt"; continue; }
    [ -d "$wt" ] || continue                             # pruned above
    # live-session guard: active Devin session dir or recent file
    # activity -> never a removal candidate this run
    if [ -n "$PROTECT" ] && printf '%s\n' "$PROTECT" | grep -qxF "$wt"; then
      echo "SKIP live-session: $wt"; continue
    fi
    head=$(git -C "$wt" rev-parse HEAD 2>/dev/null || echo "")
    # merged fast-path: HEAD contained in default branch + fully clean
    # + no file activity inside the live window -> nothing left to lose,
    # drop now (skips retention wait). worktree_active also covers agents
    # that cd into a worktree without registering it as workspace_dirs.
    if [ -n "$base" ] && [ -n "$head" ]; then
      if git -C "$repo" merge-base --is-ancestor "$head" "$base" 2>/dev/null; then
        mdirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l)
        if [ "$mdirty" -eq 0 ]; then
          if worktree_active "$wt"; then
            echo "SKIP merged-active: $wt (files touched <${LIVE_HOURS}h)"
            continue
          fi
          [ "$DRY" = 1 ] && { echo "WOULD-RM merged-clean: $wt"; continue; }
          git -C "$repo" worktree remove "$wt" 2>/dev/null \
            && echo "REMOVED merged-clean: $wt"
          continue
        fi
        echo "SKIP merged-dirty($mdirty): $wt (retention path)"
      fi
    fi
    # pushed fast-path: dispatch-wt-* + clean + card done/verified +
    # HEAD sha advertised by origin -> commits provably on the remote;
    # covers squash-merges that are never ancestors of the default
    bname=$(basename "$wt")
    if [ "$PUSHED_FP" = 1 ] && [ "$have_cards" = 1 ] \
       && [ "${bname#dispatch-wt-}" != "$bname" ] && [ -n "$head" ]; then
      pdirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l)
      if [ "$pdirty" -eq 0 ] && ! worktree_active "$wt" \
         && card_settled "$repo" "${bname#dispatch-wt-}"; then
        if [ "$lsremote_ready" = 0 ]; then
          lsremote_shas=$(git -C "$repo" ls-remote origin 2>/dev/null \
                          | awk '{print $1}')
          lsremote_ready=1
        fi
        if printf '%s\n' "$lsremote_shas" | grep -qx "$head"; then
          [ "$DRY" = 1 ] && { echo "WOULD-RM pushed-clean: $wt"; continue; }
          git -C "$repo" worktree remove "$wt" 2>/dev/null \
            && echo "REMOVED pushed-clean: $wt"
          continue
        fi
        echo "SKIP pushed-unproven: $wt (card settled but HEAD not on origin)"
      fi
    fi
    # generalized pushed fast-path: non-dispatch worktrees (named session
    # trees) — clean + inactive + HEAD advertised by origin. No card gate:
    # worktree remove keeps the branch ref, so commits survive regardless
    # of merge state; only ignored files are at risk.
    if [ "$PUSHED_FP" = 1 ] && [ "$SESSION_FP" = 1 ] && [ -n "$head" ]; then
      if [ "${bname#dispatch-wt-}" = "$bname" ]; then
        sdirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l)
        if [ "$sdirty" -eq 0 ] && ! worktree_active "$wt"; then
          if [ "$lsremote_ready" = 0 ]; then
            lsremote_shas=$(git -C "$repo" ls-remote origin 2>/dev/null \
                            | awk '{print $1}')
            lsremote_ready=1
          fi
          if printf '%s\n' "$lsremote_shas" | grep -qx "$head"; then
            [ "$DRY" = 1 ] && { echo "WOULD-RM session-pushed-clean: $wt"; continue; }
            git -C "$repo" worktree remove "$wt" 2>/dev/null \
              && echo "REMOVED session-pushed-clean: $wt"
            continue
          fi
          echo "SKIP session-pushed-unproven: $wt (HEAD not on origin)"
        fi
      fi
    fi
    # safe-only mode (disk-remediate T2): nothing beyond the two proof
    # fast-paths — dirty/unmerged trees stay for human escalation
    if [ "$SAFE_ONLY" = 1 ]; then
      echo "SKIP safe-only: $wt"
      continue
    fi
    # age = most recent activity: last commit ts vs dir mtime
    c_ts=$(git -C "$wt" log -1 --format=%ct 2>/dev/null || echo 0)
    d_ts=$(stat -c %Y "$wt")
    [ "$d_ts" -gt "$c_ts" ] && c_ts=$d_ts
    age_s=$(( $(date +%s) - c_ts ))
    # dispatch-wt-* churn gets the shorter retention; everything else
    # keeps WT_GC_RETAIN_DAYS
    case "$bname" in
      dispatch-wt-*) ret="$DISPATCH_RETAIN" ;;
      *)             ret="$RETAIN" ;;
    esac
    [ "$age_s" -lt "$((ret*86400))" ] && continue     # still active
    dirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l)
    if [ "$dirty" -eq 0 ]; then
      [ "$DRY" = 1 ] && { echo "WOULD-RM clean: $wt"; continue; }
      git -C "$repo" worktree remove "$wt" 2>/dev/null \
        && echo "REMOVED clean: $wt"
    else
      tag=$(basename "$wt")-$(date +%Y%m%d)
      [ "$DRY" = 1 ] && { echo "WOULD-SALVAGE dirty($dirty): $wt"; continue; }
      if tar czf "$SALVAGE/$tag.tgz" -C "$wt" --exclude=.git . 2>/dev/null \
         && git -C "$repo" worktree remove --force "$wt" 2>/dev/null; then
        echo "REMOVED dirty($dirty,salvaged): $wt"
      else
        echo "FAILED dirty: $wt (left in place)"
      fi
    fi
  done
done
# salvage expiry is a real delete — skip it in report-only mode
[ "$DRY" = 1 ] || find "$SALVAGE" -name "*.tgz" -mtime "+$SALVAGE_DAYS" -delete 2>/dev/null
