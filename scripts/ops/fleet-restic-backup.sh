#!/usr/bin/env bash
# fleet-restic-backup.sh — daily fleet restic backup (rebuild set).
# Canonical copy lives here (scripts/ops/); installed per-host at
# ~/.local/bin/fleet-restic-backup.sh and driven by the user unit
# fleet-restic-backup.service (timer: daily, Persistent=true).
#
# 2026-12-12 (card gdrive-dr-backup-tier, split-by-geography): remote VPS
# hosts (idc02/idc03/con01) now write DIRECT to
# rclone:gdrive:chaba-restic/<host> as primary; LAN hosts keep the
# sftp:tony@tony-dell:/dell-backup/restic-fleet/<host> repo. The script
# is repo-agnostic — RESTIC_REPOSITORY in restic-fleet.env decides; the
# pre-run reachability wait below handles both sftp: and rclone: repos.
#
# 2026-12-13 (card backup-resilience-gap-closure, FIX 2): LAN hosts get
# a gdrive FAILOVER repo. When the primary repo is unreachable after
# the NET_WAIT preflight budget — or the backup command exhausts its
# ATTEMPTS retries — the run switches to RESTIC_FALLBACK_REPOSITORY
# (rclone:gdrive:chaba-restic/<host>-failover, same RESTIC_PASSWORD,
# provisioned via the secrets flow) and retries the whole run there.
# The env FILE is never rewritten — next run tries the primary again,
# so failover is per-run, not sticky. The log always prints
# "SERVED-BY: primary|fallback (<repo url>)"; on a fallback run that
# lands snapshots the script also POSTs a heartbeat for
# RESTIC_FALLBACK_REPO_ID (declared standby:true in
# ssot.backup-repos.yml — a beat IS the failover-in-use alert).
#
# 2026-11-27 (OPS-1486, card restic-backup-intermittent-exit-fix-unpinned):
# the Persistent timer fires ~10-15s after boot, before Tailscale/routes are
# up, so restic died in ~1s with "Network is unreachable" to the sftp target
# (observed 11-23 06:46 and 11-27 09:06 — both post-boot catch-up runs).
# Fix: bounded wait-for-repo preflight + per-command retry/backoff, with
# DIAGNOSIS lines in ~/var/log/fleet-restic.log classifying the failure.
set -uo pipefail
# restic's rclone: backend execs `rclone` by name — keep ~/.local/bin on
# PATH even under a bare systemd user unit.
export PATH="$HOME/.local/bin:$PATH"
set -a; . "$HOME/.config/secrets/restic-fleet.env"; set +a
LOG="$HOME/var/log/fleet-restic.log"; mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

# restic binary: PATH first (servers ship /usr/bin/restic), else the
# user-local install (~/.local/bin/restic on tony-macbook).
RESTIC="${FLEET_RESTIC_BIN:-$(command -v restic 2>/dev/null || true)}"
[ -n "$RESTIC" ] || RESTIC="$HOME/.local/bin/restic"
RCLONE="${FLEET_RESTIC_RCLONE:-$(command -v rclone 2>/dev/null || true)}"
[ -n "$RCLONE" ] || RCLONE="$HOME/.local/bin/rclone"

# Bounded retry knobs (env-overridable for tests).
NET_WAIT="${FLEET_RESTIC_NET_WAIT:-180}"    # max s to wait for repo host pre-run
NET_POLL="${FLEET_RESTIC_NET_POLL:-10}"     # probe interval
ATTEMPTS="${FLEET_RESTIC_ATTEMPTS:-4}"      # tries per restic invocation
BACKOFF="${FLEET_RESTIC_BACKOFF:-15}"       # s, doubles per retry, capped 120

# 2026-12-02 (OPS-1566): FLEET_RESTIC_FULL_HOME=1 in restic-fleet.env opts a
# host into backing up all of $HOME (user data, models, browser profile)
# instead of the rebuild set. Excludes unchanged; other fleet hosts unaffected.
PATHS=()
if [ "${FLEET_RESTIC_FULL_HOME:-0}" = "1" ]; then
  PATHS+=("$HOME")
else
  for d in "$HOME/.config/secrets" "$HOME/.config/systemd" "$HOME/.config/containers" "$HOME/.config/devin" "$HOME/.local/bin" "$HOME/bin" "$HOME/.ssh"; do
    [ -d "$d" ] && PATHS+=("$d")
  done
  # /etc snapshot produced by the host etc-snapshot.timer unit (servers).
  [ -f /var/backups/host-etc-snapshot.tar.gz ] && PATHS+=(/var/backups/host-etc-snapshot.tar.gz)
fi

# Repo failover (card backup-resilience-gap-closure): RESTIC_FALLBACK_
# REPOSITORY in restic-fleet.env names the standby repo; unset/empty
# (remote VPS hosts — gdrive is already their primary) disables
# failover and keeps the old fail-fast behavior. RESTIC_FALLBACK_
# REPO_ID is the heartbeat repo id the script POSTs when a fallback
# run lands snapshots (standby repo in ssot.backup-repos.yml).
PRIMARY_REPOSITORY="${RESTIC_REPOSITORY:-}"
FALLBACK_REPOSITORY="${RESTIC_FALLBACK_REPOSITORY:-}"
FALLBACK_REPO_ID="${RESTIC_FALLBACK_REPO_ID:-}"
ACTIVE_REPOSITORY="$PRIMARY_REPOSITORY"
SERVED_BY="primary"

# Repo target reachability preflight. Two backend shapes:
#   sftp:tony@tony-dell:/dell-backup/restic-fleet/<host>  (LAN hosts)
#   rclone:gdrive:chaba-restic/<host>                  (remote VPS hosts)
SFTP_TARGET=""
RCLONE_REMOTE=""

repo_probe_vars() {
  # $1 = repo url -> sets SFTP_TARGET/RCLONE_REMOTE probe targets
  SFTP_TARGET=""
  RCLONE_REMOTE=""
  case "$1" in
    sftp:*@*)
      SFTP_TARGET="${1#sftp:}"
      SFTP_TARGET="${SFTP_TARGET%%:*}" ;;
    rclone:*)
      # rclone:<remote>:<path> — probe the remote root (e.g. gdrive:)
      RCLONE_REMOTE="${1#rclone:}"
      RCLONE_REMOTE="${RCLONE_REMOTE%%:*}:" ;;
  esac
}

repo_host_up() {
  if [ -n "$SFTP_TARGET" ]; then
    ssh -o ConnectTimeout=5 -o BatchMode=yes "$SFTP_TARGET" true >/dev/null 2>&1
  elif [ -n "$RCLONE_REMOTE" ]; then
    [ -x "$RCLONE" ] && "$RCLONE" lsd "$RCLONE_REMOTE" >/dev/null 2>&1
  else
    return 0
  fi
}

repo_host_label() {
  [ -n "$SFTP_TARGET" ] && echo "$SFTP_TARGET" || echo "$RCLONE_REMOTE"
}

wait_repo() {
  # $1 = repo url; bounded wait for its backend to come up.
  # 0 = reachable (possibly after waiting), 1 = still down after NET_WAIT.
  repo_probe_vars "$1"
  if [ -z "$SFTP_TARGET" ] && [ -z "$RCLONE_REMOTE" ]; then
    return 0
  fi
  local waited=0
  until repo_host_up; do
    if [ "$waited" -ge "$NET_WAIT" ]; then
      return 1
    fi
    echo "repo backend $(repo_host_label) not reachable (${waited}s/${NET_WAIT}s) — post-boot network bring-up? waiting"
    sleep "$NET_POLL"; waited=$((waited + NET_POLL))
  done
  [ "$waited" -gt 0 ] && echo "repo backend $(repo_host_label) reachable after ${waited}s wait"
  return 0
}

switch_to_fallback() {
  # Activate RESTIC_FALLBACK_REPOSITORY as the run's repo. Returns 1
  # when no usable fallback is configured or it is also unreachable.
  [ -n "$FALLBACK_REPOSITORY" ] || return 1
  [ "$FALLBACK_REPOSITORY" != "$PRIMARY_REPOSITORY" ] || return 1
  [ "$SERVED_BY" = "primary" ] || return 1
  echo "DIAGNOSIS: failing over to fallback repo $FALLBACK_REPOSITORY"
  if ! wait_repo "$FALLBACK_REPOSITORY"; then
    echo "DIAGNOSIS: fallback repo $FALLBACK_REPOSITORY unreachable after ${NET_WAIT}s — no failover target"
    return 1
  fi
  ACTIVE_REPOSITORY="$FALLBACK_REPOSITORY"
  SERVED_BY="fallback"
  RESTIC_REPOSITORY="$ACTIVE_REPOSITORY"   # exported already via set -a
  echo "SERVED-BY: fallback ($ACTIVE_REPOSITORY) — primary $PRIMARY_REPOSITORY bypassed"
  # Failover repos are provisioned lazily — init is idempotent
  # (cat config fails on a missing repo). Same RESTIC_PASSWORD as the
  # primary per the secrets-flow contract.
  if ! "$RESTIC" -r "$ACTIVE_REPOSITORY" cat config >/dev/null 2>&1; then
    echo "fallback repo uninitialized — running restic init"
    if ! "$RESTIC" -r "$ACTIVE_REPOSITORY" init; then
      echo "FATAL: restic init on fallback repo failed"
      return 1
    fi
  fi
  return 0
}

post_failover_heartbeat() {
  # Tell backup-freshness-watch this run bypassed the primary repo.
  # Best-effort — a heartbeat POST must never fail the backup run.
  [ "$SERVED_BY" = "fallback" ] || return 0
  [ -n "$FALLBACK_REPO_ID" ] || {
    echo "DIAGNOSIS: RESTIC_FALLBACK_REPO_ID unset — failover heartbeat not posted"
    return 0
  }
  local hb=""
  for cand in "$(dirname "$0")/backup-heartbeat-report.sh" \
              "$HOME/.local/bin/backup-heartbeat-report.sh"; do
    [ -x "$cand" ] && { hb="$cand"; break; }
  done
  [ -n "$hb" ] || hb="$(command -v backup-heartbeat-report.sh 2>/dev/null || true)"
  if [ -z "$hb" ]; then
    echo "DIAGNOSIS: backup-heartbeat-report.sh not found — failover heartbeat not posted"
    return 0
  fi
  "$hb" --repo "$FALLBACK_REPO_ID" --ok --src "failover-of-$PRIMARY_REPOSITORY" || true
}

# Preflight: absorb the post-boot window where Tailscale/routes aren't up yet.
if ! wait_repo "$PRIMARY_REPOSITORY"; then
  if switch_to_fallback; then
    :
  else
    echo "DIAGNOSIS: primary repo $PRIMARY_REPOSITORY unreachable after ${NET_WAIT}s — network/Tailscale still down; aborting (next timer run retries)"
    exit 1
  fi
else
  echo "SERVED-BY: primary ($ACTIVE_REPOSITORY)"
fi

diagnose() {
  # $1 = step label, $2 = captured output file
  if grep -qiE "network is unreachable|no route to host|connection timed out|connection refused|could not resolve|name or service not known|error receiving version packet|unable to open repository" "$2"; then
    echo "DIAGNOSIS[$1]: repo/network unreachable — transient drop or post-boot Tailscale not up yet"
  elif grep -qiE "already locked|repository is locked|lock.*exists" "$2"; then
    echo "DIAGNOSIS[$1]: repository lock conflict — check 'restic unlock' on the repo host"
  elif grep -qiE "wrong password|invalid password|password.*incorrect" "$2"; then
    echo "DIAGNOSIS[$1]: repo auth failure — check RESTIC_PASSWORD in restic-fleet.env"
  else
    echo "DIAGNOSIS[$1]: unclassified restic failure — see output above"
  fi
}

run_restic() {
  # $1 doubles as log label AND first restic arg (the subcommand)
  local label="$1" attempt=1 delay=$BACKOFF rc=0 out
  out="$(mktemp "$LOG.restic.XXXXXX")"
  while :; do
    echo "--- $label attempt $attempt/$ATTEMPTS $(date -Is) ---"
    if "$RESTIC" "$@" >"$out" 2>&1; then
      cat "$out"; rm -f "$out"; return 0
    else
      rc=$?
      cat "$out"
      diagnose "$label" "$out"
      if [ "$attempt" -ge "$ATTEMPTS" ]; then
        echo "FATAL: $label failed rc=$rc after $ATTEMPTS attempts"
        rm -f "$out"; return "$rc"
      fi
      echo "retrying $label in ${delay}s (attempt $((attempt+1))/$ATTEMPTS)"
      sleep "$delay"
      delay=$((delay * 2)); [ "$delay" -gt 120 ] && delay=120
      attempt=$((attempt + 1))
    fi
  done
}

# Clear stale repo locks left by killed runs before touching the repo —
# 2026-10-13 macbook: a dead PID held the lock ~43h, every forget failed
# rc=11 while backups kept succeeding. `restic unlock` drops only STALE
# locks by default (a live concurrent run's fresh lock is untouched) and
# is non-fatal here: an unreachable repo just falls through to the
# backup retry loop's own diagnosis.
"$RESTIC" unlock >/dev/null 2>&1 || true

backup_rc=0
run_restic backup "${PATHS[@]}" --exclude-caches --exclude "containers/*/data" --tag fleet-critical || backup_rc=$?
if [ "$backup_rc" -ne 0 ]; then
  # Primary exhausted its ATTEMPTS budget — give the fallback repo one
  # shot at the whole run before declaring the run failed.
  if switch_to_fallback; then
    backup_rc=0
    run_restic backup "${PATHS[@]}" --exclude-caches --exclude "containers/*/data" --tag fleet-critical || backup_rc=$?
  fi
  [ "$backup_rc" -ne 0 ] && exit "$backup_rc"
fi
# Snapshots are safe on the serving repo — report the failover beat
# BEFORE forget so a forget failure can't hide that the primary was
# bypassed. Re-unlock in case the fallback repo carries its own stale
# lock (unlock is idempotent; see note above).
post_failover_heartbeat
"$RESTIC" unlock >/dev/null 2>&1 || true
run_restic forget --tag fleet-critical --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune || exit $?

echo "=== $(date -Is) done ==="
