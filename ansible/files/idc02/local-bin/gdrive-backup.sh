#!/usr/bin/env bash
# managed by ansible-fleet:deploy-gdrive-backup — do not edit by hand
# Offload older backup artifacts to the rclone gdrive remote. Verification
# happens before any local deletion; nothing is deleted when DELETE_LOCAL
# is false.
set -euo pipefail

SRC="${GDRIVE_BACKUP_SRC:?GDRIVE_BACKUP_SRC is required}"
REMOTE="${GDRIVE_BACKUP_REMOTE:?GDRIVE_BACKUP_REMOTE is required}"
GLOB="${GDRIVE_BACKUP_GLOB:-mddb*.db}"
KEEP="${GDRIVE_BACKUP_KEEP:-2}"
DELETE_LOCAL="${GDRIVE_BACKUP_DELETE_LOCAL:-true}"

LOG="$HOME/var/log/gdrive-backup.log"
mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

# idc02 keeps rclone in ~/.local/bin, which is not always on the timer's PATH.
export PATH="$HOME/.local/bin:$PATH"
command -v rclone >/dev/null || { echo "ABORT: rclone not found"; exit 1; }
rclone listremotes | grep -qx gdrive: || \
  { echo "ABORT: gdrive remote not configured"; exit 1; }
[ -d "$SRC" ] || { echo "ABORT: source dir $SRC missing"; exit 1; }

rclone mkdir "$REMOTE"

# Oldest first? No — sort by mtime descending, then skip the newest KEEP.
mapfile -t files < <(find "$SRC" -maxdepth 1 -type f -name "$GLOB" \
  -printf '%T@ %p\n' | sort -rn | tail -n "+$((KEEP + 1))" | cut -d' ' -f2-)

for f in "${files[@]}"; do
  name="$(basename "$f")"
  echo "uploading $name -> $REMOTE/$name"
  rclone copyto "$f" "$REMOTE/$name" --transfers=1

  lsize="$(stat -c %s "$f")"
  rsize="$(rclone lsl "$REMOTE/$name" | awk '{print $1}' | head -n1)"
  if [ "$lsize" != "$rsize" ]; then
    echo "ABORT: size mismatch for $name (local=$lsize remote=$rsize)"
    exit 1
  fi

  # case-insensitive: jobs.yml declares DELETE_LOCAL: 'True' — a
  # case-sensitive compare silently kept every local copy (2026-10-13).
  if [ "${DELETE_LOCAL,,}" = "true" ]; then
    rm -f "$f"
    echo "verified and removed local $name"
  else
    echo "verified $name (local copy kept)"
  fi
done

echo "=== $(date -Is) done ==="
