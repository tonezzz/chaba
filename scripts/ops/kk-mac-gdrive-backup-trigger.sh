#!/usr/bin/env bash
# kk-mac-gdrive-backup-trigger.sh — wake-aware daily trigger running on
# tony-dell. Probes kk-mac over SSH; if awake and not yet backed up today,
# invokes /Users/kkkakk/.local/bin/kk-mac-gdrive-backup.sh directly on kk-mac
# so upload traffic goes straight kk-mac -> Google Drive.
#
# Exit handling:
#   * remote rc=0  -> stamp today's date, exit 0.
#   * remote rc=75 -> backup already running on kk-mac; skip WITHOUT stamping.
#   * other rc     -> log failure and propagate rc.
#
# Usage: kk-mac-gdrive-backup-trigger.sh [--force]
set -uo pipefail

FORCE=0
if [ "${1:-}" = "--force" ]; then
  FORCE=1
fi

STATE_DIR="$HOME/.local/state/kk-mac-gdrive-backup"
STAMP_FILE="$STATE_DIR/last_success_date"
LOG="$HOME/var/log/kk-mac-gdrive-backup.log"
TODAY="$(date +%F)"

mkdir -p "$STATE_DIR" "$HOME/var/log"

rotate_log() {
  if [ -f "$LOG" ]; then
    local sz
    sz="$(wc -c < "$LOG" | tr -d ' ')"
    if [ "${sz:-0}" -ge 10485760 ]; then
      mv -f "$LOG" "$LOG.1"
    fi
  fi
}

if [ "$FORCE" -eq 0 ] && [ -f "$STAMP_FILE" ]; then
  if [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" = "$TODAY" ]; then
    exit 0
  fi
fi

rotate_log

if ! ssh -o BatchMode=yes -o ConnectTimeout=10 kk-mac true >/dev/null 2>&1; then
  printf '=== %s skip (kk-mac offline/asleep) ===\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" >>"$LOG"
  exit 0
fi

printf '=== %s start (triggering kk-mac) ===\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" >>"$LOG"
ssh -o BatchMode=yes -o ConnectTimeout=10 \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=4 \
  kk-mac '/Users/kkkakk/.local/bin/kk-mac-gdrive-backup.sh' >>"$LOG" 2>&1
rc=$?

if [ "$rc" -eq 0 ]; then
  printf '%s\n' "$TODAY" >"$STAMP_FILE"
  printf '=== %s ok (synced %s) ===\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$TODAY" >>"$LOG"
  exit 0
fi

if [ "$rc" -eq 75 ]; then
  printf '=== %s skip (kk-mac backup already running) ===\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" >>"$LOG"
  exit 0
fi

printf '=== %s FAIL rc=%s ===\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$rc" >>"$LOG"
exit "$rc"
