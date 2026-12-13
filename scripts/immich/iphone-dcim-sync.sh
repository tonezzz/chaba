#!/usr/bin/env bash
# iPhone DCIM -> gdrive:iphone-dcim-import/dcim  (card iphone-slip-ingest-immich)
# Waits for the gvfs gphoto2 mount (iPhone in normal mode, trusted, USB),
# then rclone-copies the whole DCIM tree to Drive. Immich on con01 picks the
# files up via its "iPhone DCIM import" external library (/import) on its
# 15-min scan cycle - do NOT point Immich at this path directly and do NOT
# drop files into gdrive:immich-library (that tree is Immich-managed).
# Resumable: rclone skips files already on Drive (size+modtime match).
set -u
RCLONE=/home/tony/.local/bin/rclone   # ~/.local/bin not on systemd user PATH
GVFS=/run/user/1000/gvfs
DEST="gdrive:iphone-dcim-import/dcim"
STATE=/home/tony/.local/state/iphone-dcim-sync
LOG=$STATE/rclone.log
mkdir -p "$STATE"

find_mount() {
  find "$GVFS" -maxdepth 1 -type d -name 'gphoto2:host=*' 2>/dev/null | head -1
}

# gvfs does not auto-mount PTP after boot/login - poke it via gio using
# the URI advertised by `gio mount -l` (2026-12-12: sync stalled ~3.5h
# until a manual mount; companion unit iphone-dcim-mount.service does
# the same job on a 30s cadence).
ensure_mount() {
  local uri
  uri=$(gio mount -l 2>/dev/null | grep -oE 'gphoto2://[^/" ]+' | head -1)
  [ -n "$uri" ] && gio mount "$uri" >/dev/null 2>&1
}

while true; do
  MNT=$(find_mount)
  if [ -z "$MNT" ]; then
    echo "$(date -Is) waiting for iPhone gphoto2 mount under $GVFS"
    ensure_mount
    sleep 60
    continue
  fi
  echo "$(date -Is) syncing $MNT -> $DEST"
  "$RCLONE" copy "$MNT" "$DEST" \
    --transfers 8 --checkers 16 \
    --retries 10 --low-level-retries 30 \
    --timeout 10m --contimeout 60s \
    --stats 60s --stats-one-line \
    --log-file "$LOG" --log-level INFO
  rc=$?
  echo "$(date -Is) rclone exit=$rc"
  # rc=0 = full pass complete. Anything else = retry (resume) after cooldown.
  [ "$rc" -eq 0 ] && break
  sleep 60
done
echo "$(date -Is) sync complete"
