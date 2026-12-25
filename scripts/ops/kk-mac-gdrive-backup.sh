#!/usr/bin/env bash
# kk-mac-gdrive-backup.sh — copy KK's Mac Desktop + Downloads to Google Drive.
# Canonical copy lives in chaba repo (scripts/ops/); deployed to
# /Users/kkkakk/.local/bin/kk-mac-gdrive-backup.sh by
# ansible/playbooks/kk-mac-gdrive-backup.yml and invoked over SSH from
# tony-dell's daily wake-aware timer (kk-mac-gdrive-backup.timer) so SSH's
# existing macOS TCC grants are reused and upload traffic flows directly
# from kk-mac to Google Drive.
#
# Safety:
#   * rclone copy --update — NEVER sync (never deletes remote files).
#   * Atomic mkdir lock with stale-PID recovery (macOS ships no flock).
#   * Lock-skip returns exit 75 (EX_TEMPFAIL) so callers do NOT stamp success.
#   * Rotates log at 10 MiB to keep disk usage bounded.
#
# Env overrides (testing): KK_MAC_BACKUP_RCLONE, KK_MAC_BACKUP_DEST_ROOT,
#                          KK_MAC_BACKUP_FOLDERS.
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

DEST_ROOT="${KK_MAC_BACKUP_DEST_ROOT:-gdrive:KK-Mac-Backup}"
FOLDERS="${KK_MAC_BACKUP_FOLDERS:-Desktop Downloads}"
LOG="$HOME/var/log/kk-mac-gdrive-backup.log"
CACHE_DIR="$HOME/.cache/kk-mac-gdrive-backup"
LOCKDIR="$CACHE_DIR/run.lock"

mkdir -p "$HOME/var/log" "$CACHE_DIR"

rotate_log() {
  if [ -f "$LOG" ]; then
    local sz
    sz="$(wc -c < "$LOG" | tr -d ' ')"
    if [ "${sz:-0}" -ge 10485760 ]; then
      mv -f "$LOG" "$LOG.1"
    fi
  fi
}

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
    return 75
  fi

  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) recovering stale lock (old_pid=${old_pid:-none}) ==="
  rm -rf "$LOCKDIR"
  if mkdir "$LOCKDIR" 2>/dev/null; then
    printf '%s\n' "$$" >"$LOCKDIR/pid"
    return 0
  fi

  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) skip (lock contention) ==="
  return 75
}

acquire_lock
lock_rc=$?
if [ "$lock_rc" -ne 0 ]; then
  exit "$lock_rc"
fi
trap 'rm -rf "$LOCKDIR"' EXIT INT TERM

rotate_log
log "=== $(date +%Y-%m-%dT%H:%M:%S%z) start ==="

if [ -z "$RCLONE" ] || [ ! -x "$RCLONE" ]; then
  log "DIAGNOSIS: rclone binary not found/executable (${RCLONE:-unset})."
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=1 ==="
  exit 1
fi

overall_rc=0
for folder in $FOLDERS; do
  src="$HOME/$folder"
  dest="$DEST_ROOT/$folder"

  if [ ! -d "$src" ]; then
    log "DIAGNOSIS: source directory missing ($src)."
    overall_rc=1
    continue
  fi

  if ! ls "$src" >/dev/null 2>&1; then
    log "DIAGNOSIS: cannot read source directory ($src) — check macOS TCC permissions."
    overall_rc=1
    continue
  fi

  log "source: $src  dest: $dest  rclone: $RCLONE"

  /usr/bin/nice -n 10 "$RCLONE" copy "$src/" "$dest" \
    --update \
    --exclude ".DS_Store" --exclude "**/.DS_Store" \
    --exclude "._*" --exclude "**/._*" \
    --exclude ".localized" --exclude "**/.localized" \
    --exclude ".TemporaryItems/**" --exclude "**/.TemporaryItems/**" \
    --exclude ".Trashes/**" \
    --exclude "*.crdownload" --exclude "**/*.crdownload" \
    --exclude "*.part" --exclude "**/*.part" \
    --exclude "*.download" --exclude "**/*.download" \
    --checkers 8 --transfers 4 \
    --stats 1m --stats-one-line \
    --retries 3 --low-level-retries 10 \
    --timeout 10m --contimeout 1m \
    --log-level INFO >>"$LOG" 2>&1
  rc=$?

  if [ "$rc" -ne 0 ]; then
    log "DIAGNOSIS: rclone copy failed for $folder rc=$rc — see $LOG."
    overall_rc=$rc
  fi
done

if [ "$overall_rc" -ne 0 ]; then
  log "=== $(date +%Y-%m-%dT%H:%M:%S%z) FAIL rc=$overall_rc ==="
  exit "$overall_rc"
fi

log "=== $(date +%Y-%m-%dT%H:%M:%S%z) done ==="
