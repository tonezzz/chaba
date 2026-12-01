#!/usr/bin/env bash
# kk-external-backup.sh — weekly rclone backup of KK's exFAT drive to Google Drive.
# Canonical copy lives here (chaba repo scripts/ops/); installed per-host at
# ~/.local/bin/kk-external-backup.sh and driven by the user unit
# kk-external-backup.service (timer: weekly Sun 06:00, Persistent=true).
# Card: OPS-1554 (kk-external-drive-gdrive-backup).
#
# Design (agreed 2026-11-30 with the opencode curious-knight session):
#   * rclone copy — NEVER sync. The exFAT volume was not cleanly unmounted and
#     threw I/O errors before a USB reset; unclean dir entries can make live
#     files look missing, and sync would then delete them from Drive.
#   * Fresh traversal every run; rclone dedups by size+modtime so only new or
#     changed files upload. Dest-only files are never touched.
#   * hf-cache (~83G HF model cache, re-downloadable) and filesystem junk are
#     excluded. AppleDouble ._*, .DS_Store, .fseventsd, .Spotlight-V100,
#     .Trashes, .TemporaryItems, System Volume Information.
#   * Drive absent/unmounted -> DIAGNOSIS + exit 0 (nothing to back up; the
#     Persistent timer retries next week). Mounted but rclone failure -> exit 1.
#
# Env overrides (testing): KK_BACKUP_RCLONE, KK_BACKUP_DEST, KK_BACKUP_SRC.
set -uo pipefail

RCLONE="${KK_BACKUP_RCLONE:-$HOME/.local/bin/rclone}"
REMOTE="${KK_BACKUP_REMOTE:-gdrive}"
DEST="${KK_BACKUP_DEST:-$REMOTE:KK-External-Backup/current}"
LOG="$HOME/var/log/kk-external-backup.log"
mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

# --- locate the drive -------------------------------------------------------
# Preferred mountpoint /mnt/kk-exfat-ro (manual sudo mount used for the
# 2026-11-30 initial copy); fall back to any user-session mount (udisks).
find_src() {
  local cand mp
  for cand in /mnt/kk-exfat-ro /media/"$USER"/* /run/media/"$USER"/*; do
    [ -d "$cand" ] || continue
    # marker: the drive always has hf-cache + Bird-CMS at top level
    if [ -d "$cand/hf-cache" ] && [ -d "$cand/Bird-CMS" ]; then
      findmnt -n "$cand" >/dev/null 2>&1 && { echo "$cand"; return 0; }
    fi
  done
  return 1
}

SRC="${KK_BACKUP_SRC:-}"
if [ -z "$SRC" ]; then
  SRC="$(find_src || true)"
fi

if [ -z "$SRC" ]; then
  # Last resort: ask udisks to mount the labelled volume (no sudo needed in
  # an active desktop session), then re-scan.
  if command -v udisksctl >/dev/null 2>&1; then
    udisksctl mount -b "/dev/disk/by-label/DATA_KK KAK" 2>&1 | sed 's/^/udisksctl: /'
    SRC="$(find_src || true)"
  fi
fi

if [ -z "$SRC" ]; then
  echo "DIAGNOSIS: KK exFAT drive not mounted (label DATA_KK KAK); skipping backup."
  echo "=== $(date -Is) skip (drive absent) ==="
  exit 0
fi
echo "source: $SRC  dest: $DEST"

# --- copy -------------------------------------------------------------------
"$RCLONE" copy "$SRC/" "$DEST" \
  --update \
  --exclude "hf-cache/**" \
  --exclude "._*" --exclude "**/._*" \
  --exclude ".DS_Store" --exclude "**/.DS_Store" \
  --exclude ".fseventsd/**" \
  --exclude ".Spotlight-V100/**" \
  --exclude ".Trashes/**" \
  --exclude ".TemporaryItems/**" \
  --exclude "System Volume Information/**" \
  --exclude ".com.apple.timemachine.donotpresent" \
  --checkers 16 --transfers 4 \
  --stats 1m --stats-one-line \
  --retries 3 --low-level-retries 10 \
  --timeout 10m --contimeout 1m \
  --log-level INFO
rc=$?

if [ "$rc" -ne 0 ]; then
  echo "DIAGNOSIS: rclone copy failed rc=$rc — see rclone output above."
  echo "=== $(date -Is) FAIL rc=$rc ==="
  exit "$rc"
fi
echo "=== $(date -Is) done ==="
