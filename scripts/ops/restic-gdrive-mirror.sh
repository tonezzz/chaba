#!/usr/bin/env bash
# restic-gdrive-mirror.sh — nightly gdrive DR mirror, SPLIT-BY-GEOGRAPHY
# (card gdrive-dr-backup-tier; Tony's final decision 2026-12-12, card
# comms 17:56+17:58 — supersedes the earlier hub-and-spoke proposal).
#
# Topology after the split:
#   REMOTE VPS hosts (idc02/idc03/con01) write restic DIRECT to
#     rclone:gdrive:chaba-restic/<host> as PRIMARY (datacenter pipe to
#     google CDN beats WAN->home-sdb). This script pulls a local sdb
#     mirror back for them (leg G2S below).
#   LAN hosts (tony-omen/tony-macbook/mn01 + tony-dell's own repos)
#     keep sdb primary; this script mirrors sdb -> gdrive (leg S2G).
#   rclone runs ONLY on tony-dell for the mirror legs; the remote hosts
#     run their own rclone+gdrive: remote for direct writes (provisioned
#     via the secrets flow — oauth token is never templated).
#
# Leg S2G — sdb -> gdrive (per LAN repo):
#   /dell-backup/restic                -> rclone:gdrive:chaba-restic/tony-dell
#   /dell-backup/restic-fleet/<host>   -> rclone:gdrive:chaba-restic/<host>
#   `restic -r <dest> copy --from-repo <src> latest` nightly, then the
#   same forget policy as the fleet primary (--keep-daily 7 --keep-weekly
#   4 --keep-monthly 6 --prune) so gdrive does not grow unboundedly.
#   `latest` = one fresh restore point per night; full history stays on
#   the sdb primary (restic copy preserves snapshot times, so mirror
#   snapshot ages match the source — backup-verify's <26h probe works).
#   Legs whose spec carries a 4th `copy_tags` field (comma-sep, s2g
#   tony-dell: critical,lab,home — card
#   gdrive-s2g-mirror-copies-only-latest-sna-ab6210) switch to per-tag
#   coverage: `copy --from-repo <src> --tag <t> latest` per tag +
#   `forget --tag <t> <policy>` per tag + one `prune`. Required because
#   /dell-backup/restic holds THREE tiers (critical@03:30, lab@04:30,
#   home@Sun02:00): plain `latest` resolves to whichever ran last
#   (lab since 2026-12-15 — critical mirroring silently stopped), and
#   an UNTAGGED forget keeps only the newest snap per day/week/month
#   bucket, which would evict critical AND home the same night.
#   The legacy /dell-backup/restic-fleet/{idc02,idc03} repos are NOT in
#   the s2g list — their gdrive repos are now written directly by the
#   hosts; mirroring the frozen sdb repos in would create a second
#   writer. They stay on sdb as frozen history (see restore-runbook).
#
# Leg G2S — gdrive -> sdb pull (per remote host):
#   rclone:gdrive:chaba-restic/<host>  -> /dell-backup/restic-fleet-gdrive-mirror/<host>
#   `restic -r <local-dst> copy --from-repo <gdrive-src> latest` — the
#   remote hosts' data lands on the external drive too (Tony's
#   "mirror EVERYTHING to tony-dell external drive" addition). Same
#   restic semantics both directions; local dst repo is init'd with the
#   host's fleet password so RESTIC_FROM_PASSWORD defaults to
#   RESTIC_PASSWORD (one env file per host both ways).
#   The <host>-failover legs (card backup-resilience-gap-closure) pull
#   the LAN hosts' gdrive FAILOVER repos back to sdb the same way —
#   they stay empty until a host's sdb primary is unreachable and a
#   run lands there; repo_leg SKIPs g2s legs whose src repo has no
#   snapshots yet (also covers a not-yet-init'd failover repo).
#
# Both directions then run `forget <fleet policy> --prune` on the DEST
# repo. Passwords: each leg's env file
# (~/.config/secrets/restic-*.env) is sourced per leg; the gdrive side
# reuses the SAME password as the local side (RESTIC_FROM_PASSWORD
# defaults to RESTIC_PASSWORD) — restore needs no new secrets (see
# docs/kb/restore-runbook.md).
#
# Weekly (RESTIC_GDRIVE_CHECK_DOW, default Sunday) EVERY gdrive repo —
# s2g dests AND remote primaries, i.e. all of
# rclone:gdrive:chaba-restic/* — gets `restic check
# --read-data-subset=$RESTIC_GDRIVE_CHECK_SUBSET`. The rclone: backend
# is a full restic backend (rclone serve restic --stdio), so
# init/copy/check/forget/prune all work; it is NOT a raw rclone sync
# of repo dirs (gdrive lacks atomic rename — the restic protocol
# handles it). The local g2s mirror repos are covered by the monthly
# dell-restic-check instead.
#
# Leg C — plain-file sync tiers (write-once artifacts; no restic
# semantics needed). Each leg is `name|type|src|dst`:
#   type ssh:    rsync pull src -> $STAGING/<name>/ (rsync -a --delete:
#                staging mirrors the producer exactly — files deleted
#                at the source are removed from staging AND, via the
#                rclone sync delete pass below, from gdrive; card
#                gdrive-mirror-staging-orphan-accumulation), then
#                `rclone sync --checksum` staging -> dst  (uses the
#                system ssh path — agent/config/BatchMode — same as
#                every other fleet job; rclone never touches ssh)
#   type local:  `rclone sync --checksum src dst` directly
#   type rclone: `rclone sync src dst` (src is an rclone path)
#   Absent sources: 'local' legs SKIP (absence may be legitimate);
#   'ssh' legs FAIL — every declared ssh source is expected to exist,
#   so an absent remote dir means the upstream producer broke and must
#   alert (card backup-alerting-blind-spots: SKIP+exit-0 was a blind
#   spot — the unit heartbeat stayed green while a tier silently
#   stopped mirroring). Legs named in RESTIC_GDRIVE_OPTIONAL_LEGS
#   downgrade absent-source to SKIP. Unreachable hosts / rclone / rsync
#   failures FAIL the leg -> nonzero exit -> timer-alert surfaces it.
#
# Env (all optional; defaults shown — normally templated to
# ~/.config/restic-gdrive-mirror.env by ansible role
# restic-gdrive-mirror):
#   RESTIC_GDRIVE_REMOTE          rclone:gdrive:chaba-restic   (repo root)
#   RESTIC_GDRIVE_REPOS           unset = s2g defaults; set = full s2g
#                                 list `slug|src|envfile[|copy_tags]`
#                                 tokens (set-but-empty disables s2g)
#   RESTIC_GDRIVE_EXTRA_REPOS     appended s2g legs (same format)
#   RESTIC_GDRIVE_PULL_REPOS      unset = g2s defaults; set = full g2s
#                                 list `slug|dst|envfile` tokens
#   RESTIC_GDRIVE_EXTRA_PULL_REPOS appended g2s legs (same format)
#   RESTIC_GDRIVE_CHECK_DOW       0   (0=Sun — weekday the check legs run)
#   RESTIC_GDRIVE_CHECK_SUBSET    2%  (bounds weekly gdrive egress)
#   RESTIC_GDRIVE_COPY_SPEC       latest
#   RESTIC_GDRIVE_FORGET_ARGS     "--keep-daily 7 --keep-weekly 4 --keep-monthly 6"
#   RESTIC_GDRIVE_STAGING         /dell-backup/gdrive-mirror-staging
#   RESTIC_GDRIVE_SYNC_LEGS       (default list below; set-but-empty
#                                 disables leg C)
#   RESTIC_GDRIVE_OPTIONAL_LEGS   "" — sync-leg names (space/comma-sep)
#                                 whose absent source dir is a SKIP
#                                 instead of FAIL; default: ssh legs
#                                 FAIL on absent source, local legs
#                                 always SKIP
#   RESTIC_GDRIVE_ONLY            "" | "restic" | "s2g" | "g2s" | "sync"
#
# Flags: --preflight  report-only (repo/env/rclone/gdrive/source
#         reachability; rc 0 = all legs runnable, 1 = something missing)
#         --check      force the weekly check legs regardless of weekday
#
# Log: ~/var/log/restic-gdrive-mirror.log ; flock-serialized.
set -uo pipefail

HOME_DIR="$HOME"
SECRETS_DIR="$HOME_DIR/.config/secrets"
CONF_FILE="$HOME_DIR/.config/restic-gdrive-mirror.env"
LOG="$HOME_DIR/var/log/restic-gdrive-mirror.log"
LOCK=/tmp/restic-gdrive-mirror.lock
mkdir -p "$HOME_DIR/var/log"
# restic's rclone: backend execs `rclone` by name — make sure the
# user-local install is on PATH even under a bare systemd user unit.
export PATH="$HOME_DIR/.local/bin:$PATH"

MODE="run"
for arg in "$@"; do
  case "$arg" in
    --preflight) MODE="preflight" ;;
    --check)     MODE="check" ;;
    -h|--help)   sed -n '2,60p' "$0"; exit 0 ;;
    *) echo "unknown arg: $arg" >&2; exit 64 ;;
  esac
done

# --preflight prints to stdout (ansible captures it); run/check log to file
if [ "$MODE" != "preflight" ]; then
  exec >>"$LOG" 2>&1
fi

echo "=== $(date -Is) restic-gdrive-mirror mode=$MODE start ==="

# non-secret config (templated by ansible); env always wins
if [ -f "$CONF_FILE" ]; then
  set -a; . "$CONF_FILE"; set +a
fi

RESTIC_GDRIVE_REMOTE="${RESTIC_GDRIVE_REMOTE:-rclone:gdrive:chaba-restic}"
RESTIC_GDRIVE_CHECK_DOW="${RESTIC_GDRIVE_CHECK_DOW:-0}"
RESTIC_GDRIVE_CHECK_SUBSET="${RESTIC_GDRIVE_CHECK_SUBSET:-2%}"
RESTIC_GDRIVE_COPY_SPEC="${RESTIC_GDRIVE_COPY_SPEC:-latest}"
RESTIC_GDRIVE_FORGET_ARGS="${RESTIC_GDRIVE_FORGET_ARGS:---keep-daily 7 --keep-weekly 4 --keep-monthly 6}"
RESTIC_GDRIVE_STAGING="${RESTIC_GDRIVE_STAGING:-/dell-backup/gdrive-mirror-staging}"
RESTIC_GDRIVE_ONLY="${RESTIC_GDRIVE_ONLY:-}"

RESTIC="${RESTIC_GDRIVE_RESTIC:-$(command -v restic 2>/dev/null || true)}"
[ -n "$RESTIC" ] || RESTIC="$HOME_DIR/.local/bin/restic"
RCLONE="${RESTIC_GDRIVE_RCLONE:-$(command -v rclone 2>/dev/null || true)}"
[ -n "$RCLONE" ] || RCLONE="$HOME_DIR/.local/bin/rclone"

ATTEMPTS="${RESTIC_GDRIVE_ATTEMPTS:-3}"
BACKOFF="${RESTIC_GDRIVE_BACKOFF:-20}"
NET_WAIT="${RESTIC_GDRIVE_NET_WAIT:-120}"
NET_POLL="${RESTIC_GDRIVE_NET_POLL:-10}"

FAILED=0
SKIPPED=0

log()  { echo "[$(date '+%F %T')] $*"; }
diag() { log "DIAGNOSIS: $*"; }

# ---------- binaries / remote preflight ----------

preflight_binaries() {
  local rc=0
  [ -x "$RESTIC" ]  || { diag "restic binary missing ($RESTIC)"; rc=1; }
  [ -x "$RCLONE" ]  || { diag "rclone binary missing ($RCLONE)"; rc=1; }
  if [ -x "$RCLONE" ]; then
    if ! "$RCLONE" listremotes 2>/dev/null | grep -qx 'gdrive:'; then
      diag "gdrive: rclone remote not configured for user $USER — provision rclone.conf oauth first"
      rc=1
    fi
  fi
  return $rc
}

# ---------- restic repo legs ----------

# S2G: slug|src_local|envfile   -> dest $RESTIC_GDRIVE_REMOTE/<slug>
# G2S: slug|dst_local|envfile   -> src  $RESTIC_GDRIVE_REMOTE/<slug>
# CHECK: slug|gdrive_repo|envfile (built from both — every gdrive repo)
declare -a S2G_LEGS=()
declare -a G2S_LEGS=()
declare -a CHECK_LEGS=()

parse_leg_specs() {
  # $1 = var name holding whitespace-separated `a|b|c[|d]` tokens
  local spec a b c d
  for spec in ${!1:-}; do
    [ -z "$spec" ] && continue
    IFS='|' read -r a b c d <<<"$spec"
    [ -n "$a" ] && [ -n "$b" ] && printf '%s\n' "$a|$b|$c${d:+|$d}"
  done
}

build_repo_legs() {
  S2G_LEGS=(); G2S_LEGS=(); CHECK_LEGS=()

  # s2g — LAN hosts whose sdb repo is the primary (explicit list = the
  # decided topology; NOT auto-discovered so the frozen legacy
  # restic-fleet/{idc02,idc03} repos can never become a second writer
  # into the now-direct gdrive repos)
  if [ "${RESTIC_GDRIVE_REPOS+x}" = "x" ]; then
    while IFS= read -r leg; do S2G_LEGS+=("$leg"); done \
      < <(parse_leg_specs RESTIC_GDRIVE_REPOS)
  else
    S2G_LEGS=(
      "tony-dell|/dell-backup/restic|restic-dell.env|critical,lab,home"
      "tony-omen|/dell-backup/restic-fleet/tony-omen|restic-fleet-tony-omen.env"
      "tony-macbook|/dell-backup/restic-fleet/tony-macbook|restic-fleet-tony-macbook.env"
      "mn01|/dell-backup/restic-fleet/mn01|restic-fleet-mn01.env"
    )
  fi
  while IFS= read -r leg; do S2G_LEGS+=("$leg"); done \
    < <(parse_leg_specs RESTIC_GDRIVE_EXTRA_REPOS)

  # g2s — remote VPS hosts whose PRIMARY is the gdrive repo; pull a
  # local sdb mirror so their data also lands on the external drive
  if [ "${RESTIC_GDRIVE_PULL_REPOS+x}" = "x" ]; then
    while IFS= read -r leg; do G2S_LEGS+=("$leg"); done \
      < <(parse_leg_specs RESTIC_GDRIVE_PULL_REPOS)
  else
    G2S_LEGS=(
      "idc02|/dell-backup/restic-fleet-gdrive-mirror/idc02|restic-fleet-idc02.env"
      "idc03|/dell-backup/restic-fleet-gdrive-mirror/idc03|restic-fleet-idc03.env"
      "con01|/dell-backup/restic-fleet-gdrive-mirror/con01|restic-fleet-con01.env"
      # LAN-host gdrive FAILOVER repos (card
      # backup-resilience-gap-closure): written directly by the hosts
      # only while their sdb primary is unreachable; pulled back to
      # sdb here so failover data is never stranded on gdrive. Empty
      # until first failover — repo_leg skips snapshot-less srcs.
      "tony-omen-failover|/dell-backup/restic-fleet-gdrive-mirror/tony-omen-failover|restic-fleet-tony-omen.env"
      "mn01-failover|/dell-backup/restic-fleet-gdrive-mirror/mn01-failover|restic-fleet-mn01.env"
      "tony-macbook-failover|/dell-backup/restic-fleet-gdrive-mirror/tony-macbook-failover|restic-fleet-tony-macbook.env"
    )
  fi
  while IFS= read -r leg; do G2S_LEGS+=("$leg"); done \
    < <(parse_leg_specs RESTIC_GDRIVE_EXTRA_PULL_REPOS)

  # weekly check covers EVERY gdrive repo (s2g dests + remote
  # primaries); spec: dir|slug|gdrive_repo|envfile so RESTIC_GDRIVE_ONLY
  # can filter by direction
  local seen=" " dir leg slug _p envf _tags
  local -a legs=()
  for dir in s2g g2s; do
    if [ "$dir" = s2g ]; then legs=("${S2G_LEGS[@]}"); else legs=("${G2S_LEGS[@]}"); fi
    for leg in "${legs[@]}"; do
      [ -z "$leg" ] && continue
      IFS='|' read -r slug _p envf _tags <<<"$leg"
      case "$seen" in *" $slug "*) continue ;; esac
      seen="$seen$slug "
      CHECK_LEGS+=("$dir|$slug|$RESTIC_GDRIVE_REMOTE/$slug|$envf")
    done
  done
}

run_restic() {
  # retry wrapper; runs inside caller's env (sourced secrets)
  # $1 = label, rest = restic args
  local label="$1"; shift
  local attempt=1 delay=$BACKOFF rc=0 out
  out="$(mktemp "$LOG.restic.XXXXXX")"
  while :; do
    if "$RESTIC" "$@" >"$out" 2>&1; then
      cat "$out"; rm -f "$out"; return 0
    fi
    rc=$?
    cat "$out"
    if grep -qiE "network is unreachable|no route to host|connection timed out|connection refused|could not resolve|error receiving version|temporary failure" "$out"; then
      diag "$label: network/rclone transport failure"
    elif grep -qiE "already locked|repository is locked|lock.*exists" "$out"; then
      diag "$label: repository lock conflict"
    elif grep -qiE "wrong password|invalid password|password.*incorrect|wrong secret" "$out"; then
      diag "$label: repo auth failure — check RESTIC_PASSWORD env file"
    else
      diag "$label: unclassified restic failure rc=$rc"
    fi
    if [ "$attempt" -ge "$ATTEMPTS" ]; then
      echo "FATAL: $label failed rc=$rc after $ATTEMPTS attempts"
      rm -f "$out"; return "$rc"
    fi
    echo "retrying $label in ${delay}s (attempt $((attempt+1))/$ATTEMPTS)"
    sleep "$delay"; delay=$((delay * 2)); [ "$delay" -gt 120 ] && delay=120
    attempt=$((attempt + 1))
  done
}

load_repo_env() {
  # $1 = envfile basename under ~/.config/secrets; sources it with
  # `set -a` and validates a password is present. Runs inside the
  # caller's (sub)shell so secrets never leak between legs.
  set -a
  if [ -n "$1" ]; then
    if [ ! -f "$SECRETS_DIR/$1" ]; then
      diag "secrets env $SECRETS_DIR/$1 missing — cannot auth repo"
      return 42
    fi
    # shellcheck disable=SC1090
    . "$SECRETS_DIR/$1"
  fi
  set +a
  if [ -z "${RESTIC_PASSWORD:-}${RESTIC_PASSWORD_FILE:-}" ]; then
    diag "no RESTIC_PASSWORD/RESTIC_PASSWORD_FILE in ${1:-<none>}"
    return 42
  fi
  # the gdrive side reuses the SAME password as the local side
  # (RESTIC_FROM_PASSWORD defaults to RESTIC_PASSWORD)
  export RESTIC_FROM_PASSWORD="${RESTIC_FROM_PASSWORD:-$RESTIC_PASSWORD}"
}

repo_leg() {
  # $1 = s2g|g2s, $2 = slug|localpath|envfile[|copy_tags] ; runs
  # entirely in a subshell with that repo's env. copy_tags (comma-sep)
  # switches the leg to per-tag coverage — see header note: needed
  # when a repo holds multiple snapshot tiers whose `latest` picks
  # would starve each other.
  local dir="$1" spec="$2" slug path envf tags src dst
  IFS='|' read -r slug path envf tags <<<"$spec"
  if [ "$dir" = "s2g" ]; then
    src="$path"; dst="$RESTIC_GDRIVE_REMOTE/$slug"
  else
    src="$RESTIC_GDRIVE_REMOTE/$slug"; dst="$path"
    # g2s src may be a standby/failover repo that is uninitialized or
    # still empty until first failover — skip the leg instead of
    # failing the run (restic copy would fail to OPEN a missing repo;
    # an initialized-but-empty one copies nothing anyway). Probed in a
    # throwaway subshell so the leg's own env stays isolated; also
    # avoids init'ing a pointless empty local mirror repo.
    if [ -f "$SECRETS_DIR/$envf" ]; then
      local snaps
      snaps="$( set -a; . "$SECRETS_DIR/$envf"; set +a
        "$RESTIC" -r "$src" snapshots --latest 1 --json 2>/dev/null \
        | grep -c '"time"' || true )"
      if [ "${snaps:-0}" -eq 0 ]; then
        log "$slug: gdrive src $src has no snapshots yet (failover standby) — SKIP"
        SKIPPED=$((SKIPPED+1)); return 0
      fi
    fi
  fi
  log "--- repo leg $dir $slug: $src -> $dst ---"

  (
    load_repo_env "$envf" || exit $?

    # init dst repo if needed (cat config fails on a missing repo);
    # local dsts need their parent dir first (/dell-backup/.../slug)
    case "$dst" in
      /*) mkdir -p "$(dirname "$dst")" ;;
    esac
    if ! "$RESTIC" -r "$dst" cat config >/dev/null 2>&1; then
      log "$slug: initializing repo $dst"
      run_restic "$slug init" -r "$dst" init || exit $?
    fi

    if [ -n "$tags" ]; then
      # per-tag coverage: copy the latest snap of EACH declared tag,
      # then forget per tag. restic copy is idempotent per source
      # snapshot (re-copying an already-mirrored snap is a no-op), so
      # nightly runs only upload genuinely new tier snapshots.
      local tag
      for tag in ${tags//,/ }; do
        [ -z "$tag" ] && continue
        # skip cleanly when the src has no snaps of this tag yet
        # (e.g. home tier before its first Sunday run)
        local n
        n="$("$RESTIC" -r "$src" snapshots --tag "$tag" --latest 1 \
              --json 2>/dev/null | grep -c '"time"' || true)"
        if [ "${n:-0}" -eq 0 ]; then
          log "$slug: no '$tag'-tagged snapshots in $src — copy SKIP"
          continue
        fi
        run_restic "$slug copy-$tag" -r "$dst" copy --from-repo "$src" \
          --tag "$tag" latest || exit $?
      done
      # per-tag forget (NO --prune here): an untagged forget keeps only
      # the newest snap per day/week/month bucket across ALL tags, which
      # would evict same-day tiers (lab@04:30 beats critical@03:30) and
      # weekly home entirely. forgets only drop snapshot entries; the
      # single prune below reaps the unreferenced packs once.
      for tag in ${tags//,/ }; do
        [ -z "$tag" ] && continue
        run_restic "$slug forget-$tag" -r "$dst" forget --tag "$tag" \
          $RESTIC_GDRIVE_FORGET_ARGS || exit $?
      done
      run_restic "$slug prune" -r "$dst" prune || exit $?
    else
      run_restic "$slug copy" -r "$dst" copy --from-repo "$src" "$RESTIC_GDRIVE_COPY_SPEC" || exit $?

      run_restic "$slug forget" -r "$dst" forget $RESTIC_GDRIVE_FORGET_ARGS --prune || exit $?
    fi
    log "$slug: leg done"
  )
}

check_leg() {
  # $1 = dir|slug|gdrive_repo|envfile — weekly `restic check` of the
  # gdrive-side repo itself (s2g dests AND remote-host primaries)
  local spec="$1" dir slug repo envf
  IFS='|' read -r dir slug repo envf <<<"$spec"
  log "--- gdrive check $dir/$slug: $repo ---"
  (
    load_repo_env "$envf" || exit $?
    run_restic "$slug gdrive-check" -r "$repo" \
      check --read-data-subset="$RESTIC_GDRIVE_CHECK_SUBSET" || exit $?
    log "$slug: gdrive check done"
  )
}

# ---------- plain-file sync legs ----------

declare -a SYNC_LEGS=()
build_sync_legs() {
  SYNC_LEGS=()
  [ "${RESTIC_GDRIVE_ONLY:-}" = "restic" ] && return
  # set-but-empty disables leg B entirely (doc: RESTIC_GDRIVE_SYNC_LEGS "")
  if [ "${RESTIC_GDRIVE_SYNC_LEGS+x}" = "x" ]; then
    # legs are whitespace-separated `name|type|src|dst` tokens (no spaces
    # inside a leg by construction)
    local spec
    for spec in ${RESTIC_GDRIVE_SYNC_LEGS}; do
      [ -n "$spec" ] && SYNC_LEGS+=("$spec")
    done
    return
  fi
  # defaults — the decided scope: mddb-backups-idc03 + secrets + vault
  # + obsidian (Ada memory) vault tarballs. '|' delimited:
  #   name|type|src|dst
  SYNC_LEGS=(
    "mddb-backups-idc03|ssh|idc02:~/mddb-backups-idc03|gdrive:chaba-mddb-backups/"
    "secrets-backup|ssh|idc02:~/secrets-backup|gdrive:chaba-secrets-backup/"
    "obsidian-vault|ssh|idc03:~/obsidian-backups|gdrive:chaba-obsidian-backups/"
    "ansible-vault|local|$HOME_DIR/CascadeProjects/chaba/ansible/inventory|gdrive:chaba-vault/ansible-inventory/"
  )
}

ssh_dir_exists() {
  # $1 = host, $2 = remote path (may start with ~ — must stay unquoted
  # remote-side or the tilde won't expand)
  ssh -o BatchMode=yes -o ConnectTimeout=10 "$1" "test -d $2" >/dev/null 2>&1
}

leg_optional() {
  # $1 = leg name — RESTIC_GDRIVE_OPTIONAL_LEGS is a space/comma-separated
  # list of legs whose absent source is a SKIP, not a FAIL
  local want="$1" o opts="${RESTIC_GDRIVE_OPTIONAL_LEGS:-}"
  opts="${opts//,/ }"
  for o in $opts; do
    [ -n "$o" ] && [ "$o" = "$want" ] && return 0
  done
  return 1
}

sync_leg() {
  # $1 = name|type|src|dst
  local spec="$1" name type src dst staging
  IFS='|' read -r name type src dst <<<"$spec"
  log "--- sync leg $name: $type $src -> $dst ---"

  case "$type" in
    local)
      if [ ! -d "$src" ]; then
        log "SKIP $name: local dir $src absent"
        SKIPPED=$((SKIPPED+1)); return 0
      fi
      run_rclone "$name" sync --checksum "$src" "$dst" || return $?
      ;;
    rclone)
      run_rclone "$name" sync --checksum "$src" "$dst" || return $?
      ;;
    ssh)
      local host="${src%%:*}" rpath="${src#*:}"
      if ! ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" true >/dev/null 2>&1; then
        diag "$name: ssh to $host unreachable"
        FAILED=$((FAILED+1)); return 1
      fi
      if ! ssh_dir_exists "$host" "$rpath"; then
        if leg_optional "$name"; then
          log "SKIP $name: $host:$rpath absent (optional leg)"
          SKIPPED=$((SKIPPED+1)); return 0
        fi
        diag "$name: $host:$rpath absent — upstream producer likely broke (mark RESTIC_GDRIVE_OPTIONAL_LEGS=$name to downgrade to SKIP)"
        FAILED=$((FAILED+1)); return 1
      fi
      staging="$RESTIC_GDRIVE_STAGING/$name"
      mkdir -p "$staging"
      # rsync pull (system ssh — agent/config, same as fleet jobs).
      # --delete: staging is a pure pull cache — it must mirror the
      # producer exactly or files deleted upstream accumulate forever
      # and rclone sync re-uploads them to gdrive permanently (the
      # orphans this card fixes). Verified 2026-12-13: nothing else
      # consumes $STAGING — restic-restore-drill reads the gdrive dst
      # directly, not staging.
      if ! rsync -a --delete --timeout=300 "$src/" "$staging/"; then
        diag "$name: rsync pull $src failed"
        FAILED=$((FAILED+1)); return 1
      fi
      run_rclone "$name" sync --checksum "$staging/" "$dst" || return $?
      ;;
    *)
      diag "$name: unknown leg type '$type'"
      FAILED=$((FAILED+1)); return 1 ;;
  esac
}

run_rclone() {
  # $1 = label, rest = rclone args
  local label="$1"; shift
  local attempt=1 delay=$BACKOFF rc=0 out
  out="$(mktemp "$LOG.rclone.XXXXXX")"
  while :; do
    if "$RCLONE" "$@" >"$out" 2>&1; then
      tail -5 "$out" | sed 's/^/    /'
      rm -f "$out"; return 0
    fi
    rc=$?
    tail -15 "$out"
    if grep -qiE "network is unreachable|no route to host|connection timed out|connection refused|could not resolve|temporary failure|i/o timeout" "$out"; then
      diag "$label: network failure"
    else
      diag "$label: rclone failure rc=$rc"
    fi
    if [ "$attempt" -ge "$ATTEMPTS" ]; then
      echo "FATAL: $label failed rc=$rc after $ATTEMPTS attempts"
      rm -f "$out"; return "$rc"
    fi
    echo "retrying $label in ${delay}s (attempt $((attempt+1))/$ATTEMPTS)"
    sleep "$delay"; delay=$((delay * 2)); [ "$delay" -gt 120 ] && delay=120
    attempt=$((attempt + 1))
  done
}

# ---------- orchestration ----------

exec 9>"$LOCK"
if [ "$MODE" != "preflight" ]; then
  flock -n 9 || { log "another mirror run holds $LOCK — exit"; exit 0; }
fi

preflight_binaries || { echo "=== $(date -Is) ABORT: preflight failed ==="; exit 1; }

build_repo_legs
build_sync_legs

repo_pw_state() {
  # $1 = envfile basename -> "set"|"MISSING"
  local envpath="$SECRETS_DIR/$1"
  if [ -f "$envpath" ] && grep -qE '^RESTIC_PASSWORD=.' "$envpath"; then
    echo "set"
  else
    echo "MISSING"
  fi
}

repo_legs_active() {
  # echoes the repo-leg directions that RESTIC_GDRIVE_ONLY allows:
  # ""/"restic" -> "s2g g2s", "s2g"/"g2s" -> that one only, "sync" -> none
  case "${RESTIC_GDRIVE_ONLY:-}" in
    sync)            echo "" ;;
    s2g)             echo "s2g" ;;
    g2s)             echo "g2s" ;;
    *)               echo "s2g g2s" ;;
  esac
}

sync_legs_active() {
  # file-tier sync legs run for "" and "sync" only
  case "${RESTIC_GDRIVE_ONLY:-}" in
    sync|"") echo "yes" ;;
    *)         echo "no" ;;
  esac
}

if [ "$MODE" = "preflight" ]; then
  echo "preflight: restic=$RESTIC rclone=$RCLONE"
  echo "preflight: gdrive remote OK"
  local_rc=0
  report_repo_leg() {
    # $1 = direction label, $2 = slug|localpath|envfile[|copy_tags]
    local label="$1" leg="$2" slug path envf tags pw lstate
    IFS='|' read -r slug path envf tags <<<"$leg"
    pw="$(repo_pw_state "$envf")"
    case "$path" in
      /*) [ -d "$path" ] && lstate="dir" || lstate="absent-or-not-yet" ;;
      *)  lstate="remote" ;;
    esac
    echo "preflight repo $label: $slug local=$path env=$envf password=$pw localdir=$lstate gdrive=$RESTIC_GDRIVE_REMOTE/$slug${tags:+ copy_tags=$tags}"
    [ "$pw" = "set" ] || local_rc=1
    # s2g sources must already exist (they are the primaries); g2s
    # dsts may legitimately not exist yet (init creates them)
    if [ "$label" = "s2g" ] && [ "$lstate" = "absent-or-not-yet" ]; then
      local_rc=1
    fi
  }
  for leg in "${S2G_LEGS[@]:-}"; do [ -n "$leg" ] && report_repo_leg s2g "$leg"; done
  for leg in "${G2S_LEGS[@]:-}"; do [ -n "$leg" ] && report_repo_leg g2s "$leg"; done
  for leg in "${CHECK_LEGS[@]:-}"; do
    [ -z "$leg" ] && continue
    IFS='|' read -r cdir cslug crepo cenvf <<<"$leg"
    pw="$(repo_pw_state "$cenvf")"
    echo "preflight check: $cdir/$cslug repo=$crepo env=$cenvf password=$pw"
    [ "$pw" = "set" ] || local_rc=1
  done
  for leg in "${SYNC_LEGS[@]:-}"; do
    [ -z "$leg" ] && continue
    IFS='|' read -r name type src dst <<<"$leg"
    sstate="declared"
    case "$type" in
      local)
        [ -d "$src" ] && sstate="dir-present" || sstate="ABSENT"
        ;;
      ssh)
        host="${src%%:*}" rpath="${src#*:}"
        if ! ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" true >/dev/null 2>&1; then
          sstate="HOST-UNREACHABLE"
        elif ssh_dir_exists "$host" "$rpath"; then
          sstate="dir-present"
        else
          sstate="ABSENT"
        fi
        ;;
    esac
    opt=""
    # absent-source is an issue only where run-mode would FAIL: ssh legs
    # (local legs SKIP by design; rclone legs stay 'declared' — a deep
    # remote check costs a gdrive list per leg)
    if [ "$sstate" = "ABSENT" ] && [ "$type" = "ssh" ]; then
      if leg_optional "$name"; then opt=" (optional)"; else local_rc=1; fi
    elif [ "$sstate" = "HOST-UNREACHABLE" ]; then
      local_rc=1
    fi
    echo "preflight sync: $name type=$type src=$src dst=$dst source=$sstate$opt"
  done
  if [ "$local_rc" = 0 ] && [ "$(repo_legs_active)" != "" ] \
     && [ "${#S2G_LEGS[@]}" -eq 0 ] && [ "${#G2S_LEGS[@]}" -eq 0 ]; then
    echo "preflight: no repo legs configured — check RESTIC_GDRIVE_*_REPOS / /dell-backup"
    local_rc=1
  fi
  [ "$local_rc" = 0 ] && echo "preflight: OK" || echo "preflight: ISSUES FOUND"
  exit $local_rc
fi

# wait briefly for WAN (post-boot catch-up runs race DHCP/Tailscale).
# Only applies to rclone: destinations — derive the remote name from
# RESTIC_GDRIVE_REMOTE (rclone:<remote>:<path>).
rclone_remote=""
case "$RESTIC_GDRIVE_REMOTE" in
  rclone:*) rclone_remote="${RESTIC_GDRIVE_REMOTE#rclone:}"; rclone_remote="${rclone_remote%%:*}:" ;;
esac
if [ -n "$rclone_remote" ]; then
  waited=0
  until "$RCLONE" lsd "$rclone_remote" >/dev/null 2>&1; do
    if [ "$waited" -ge "$NET_WAIT" ]; then
      diag "gdrive remote $rclone_remote unreachable after ${waited}s — aborting (next timer run retries)"
      echo "=== $(date -Is) ABORT: gdrive unreachable ==="
      exit 1
    fi
    log "gdrive remote not reachable yet (${waited}s/${NET_WAIT}s) — waiting"
    sleep "$NET_POLL"; waited=$((waited + NET_POLL))
  done
  [ "$waited" -gt 0 ] && log "gdrive remote reachable after ${waited}s wait"
fi

ACTIVE_DIRS=" $(repo_legs_active) "

# sdb mount guard — g2s dsts and sync staging all live under
# /dell-backup. If sdb is unmounted those paths land on the rootfs:
# a g2s leg would `restic init` a fresh repo there and pull the whole
# gdrive primary onto the wrong disk. The pre-existing sdb repo dirs
# are the sentinel; s2g legs are unaffected (missing src just fails
# the copy, nothing is written locally).
if { [[ "$ACTIVE_DIRS" == *" g2s "* ]] || [ "$(sync_legs_active)" = "yes" ]; } \
   && [ ! -d /dell-backup/restic ] && [ ! -d /dell-backup/restic-fleet ]; then
  diag "/dell-backup not populated (sdb unmounted?) — skipping g2s + sync legs; s2g unaffected"
  G2S_LEGS=()
  SYNC_LEGS=()
fi

if [[ "$ACTIVE_DIRS" == *" s2g "* ]]; then
  for leg in ${S2G_LEGS[@]+"${S2G_LEGS[@]}"}; do
    [ -z "$leg" ] && continue
    repo_leg s2g "$leg" || FAILED=$((FAILED+1))
  done
fi
if [[ "$ACTIVE_DIRS" == *" g2s "* ]]; then
  for leg in ${G2S_LEGS[@]+"${G2S_LEGS[@]}"}; do
    [ -z "$leg" ] && continue
    repo_leg g2s "$leg" || FAILED=$((FAILED+1))
  done
fi

# weekly gdrive-side integrity check — every repo in CHECK_LEGS whose
# direction is active (s2g dests and/or remote primaries)
if [ "$MODE" = "check" ] || \
   { [ "$MODE" = "run" ] && [ "$(date +%w)" = "$RESTIC_GDRIVE_CHECK_DOW" ]; }; then
  for leg in ${CHECK_LEGS[@]+"${CHECK_LEGS[@]}"}; do
    [ -z "$leg" ] && continue
    IFS='|' read -r cdir _cslug _crepo _cenv <<<"$leg"
    case "$ACTIVE_DIRS" in
      *" $cdir "*) ;;
      *) continue ;;
    esac
    check_leg "$leg" || FAILED=$((FAILED+1))
  done
fi

if [ "$(sync_legs_active)" = "yes" ]; then
  for leg in ${SYNC_LEGS[@]+"${SYNC_LEGS[@]}"}; do
    [ -z "$leg" ] && continue
    sync_leg "$leg" || FAILED=$((FAILED+1))
  done
fi

echo "=== $(date -Is) done failed=$FAILED skipped=$SKIPPED ==="
[ "$FAILED" -eq 0 ]
