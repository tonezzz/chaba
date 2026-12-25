#!/usr/bin/env bash
# kk-mac-gdrive-backup.sh — copy KK's Mac Desktop to Google Drive via rclone.
# Canonical copy lives in chaba repo (scripts/ops/); deployed to
# /Users/kkkakk/.local/bin/kk-mac-gdrive-backup.sh by
# ansible/playbooks/kk-mac-gdrive-backup.yml and invoked over SSH from
# tony-dell's daily wake-aware timer (kk-mac-gdrive-backup.timer) so SSH's
# existing macOS TCC Desktop grant is reused and upload traffic flows directly
# from kk-mac to Google Drive.
#
# Safety:
#   * rclone copy --update — NEVER sync (never deletes remote files).
#   * Atomic mkdir lock with stale-PID recovery (macOS ships no flock).
#
# Env overrides (testing): KK_MAC_BACKUP_RCLONE, KK_MAC_BACKUP_SRC,
#                          KK_MAC_BACKUP_DEST.
set -uo pipefail

RCLONE="${KK_MAC_BACKUP_RCLONE:-}"
if [ -z "$RCLONE" ]; then
  if [ -x /opt/homebrew/bin/rclone ]; then
    RCLONE=/opt/homebrew/bin/rclone
  elif [ -x "$HOME/.local/bin/rclone" ]; then
    RCLONE="$HOME/.local/bin/rclone"
  else
    RCLONE="$(command -v rclone || true)"
  fi
fi

SRC="${KK_MAC_BACKUP_SRC:-$HOME/Desktop}"
DEST="${KK_MAC_BACKUP_DEST:-gdrive:KK-Mac-Backup/Desktop}"
LOG="$HOME/var/log/kk-mac-gdrive-backup.log"
CACHE_DIR="$HOME/.cache/kk-mac-gdrive-backup"
LOCKDIR="$CACHE_DIR/run.lock"

mkdir -p "$HOME/var/log" "$CACHE_DIR"

log() {
  local line="$*"
  printf '%s\n' "$line" >>"$LOG"
  printf '%s\n' "$line"
}

acquire_lock() {
  if mkdir "$LOCKDIR" 2>/dev/null; then
    printf '%s\n' "$$" >"$LOCKDIR/pid"
    return 0
  fi

  local old_pid=""
  if [ -f "$LOCKDIR/pid" ]; then
    old_pid="$(cat "$LOCKDIR/pid" 2>/dev/null || true)"
  fi

  if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
    log "=== $(date +%Y-%m-%dT%H:%M:%S%z) skip (already running pid=$old_pid) ==="
    return 1
  fi

  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) recovering stale lock (old_pid=${old_pid:-none}) ==="
  rm -rf "$LOCKDIR"
  if mkdir "$LOCKDIR" 2>/dev/null; then
    printf '%s\n' "$$" >"$LOCKDIR/pid"
    return 0
  fi

  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) skip (lock contention) ==="
  return 1
}

if ! acquire_lock; then
  exit 0
fi
trap 'rm -rf "$LOCKDIR"' EXIT INT TERM

log "=== $(date +%Y-%m-%dT%H:%M:%S%z) start ==="

if [ -z "$RCLONE" ] || [ ! -x "$RCLONE" ]; then
  log "DIAGNOSIS: rclone binary not found/executable (${RCLONE:-unset})."
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=1 ==="
  exit 1
fi

if [ ! -d "$SRC" ]; then
  log "DIAGNOSIS: source directory missing ($SRC)."
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=1 ==="
  exit 1
fi

if ! ls "$SRC" >/dev/null 2>&1; then
  log "DIAGNOSIS: cannot read source directory ($SRC) — check macOS TCC permissions."
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=1 ==="
  exit 1
fi

log "source: $SRC  dest: $DEST  rclone: $RCLONE"

/usr/bin/nice -n 10 "$RCLONE" copy "$SRC/" "$DEST" \
  --update \
  --exclude ".DS_Store" --exclude "**/.DS_Store" \
  --exclude "._*" --exclude "**/._*" \
  --exclude ".localized" --exclude "**/.localized" \
  --exclude ".TemporaryItems/**" --exclude "**/.TemporaryItems/**" \
  --exclude ".Trashes/**" \
  --checkers 8 --transfers 4 \
  --stats 1m --stats-one-line \
  --retries 3 --low-level-retries 10 \
  --timeout 10m --contimeout 1m \
  --log-level INFO >>"$LOG" 2>&1
rc=$?

if [ "$rc" -ne 0 ]; then
  log "DIAGNOSIS: rclone copy failed rc=$rc — see $LOG."
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=$rc ==="
  exit "$rc"
fi

log "=== $(date +%Y-%m-%dT%H:%M:%S%z) done ==="
