#!/usr/bin/env bash
# mddb-backup-remote-retention.sh — bound the idc02 mddb-backups-idc03
# hot tier (card idc02-disk-97, 2026-12-13).
#
# Why: mddb-backup-offload.sh ships every dated snapshot to
# idc02:~/mddb-backups-idc03 and never prunes the remote side — the dir
# grows ~10G/week (56G by 2026-12-13) and was the #1 disk consumer.
# The gdrive-dr-backup-tier mirror (restic-gdrive-mirror leg C) syncs
# this dir to gdrive:chaba-mddb-backups/, so whatever stays here stays
# "hot" in gdrive too; this script bounds the hot set and moves older
# snapshots to a COLD archive path that leg C never touches.
#
# Policy: per bank keep newest KEEP dated snapshots hot; every older
# dated snapshot is rclone-copied to ARCHIVE (size-verified) BEFORE the
# local copy is removed — a failed/absent archive copy is never deleted.
# *-pre-* upgrade snapshots are excluded entirely (they die via
# mddb-pre-upgrade-prune.py's soak lifecycle, not by age).
#
# Runs on idc02 (the files and the rclone gdrive: remote live there —
# gdrive-backup.timer already proves both).
#
# Usage:
#   mddb-backup-remote-retention.sh          # dry-run report
#   mddb-backup-remote-retention.sh --apply  # archive + delete
#
# Env:
#   MDDB_REMOTE_BACKUP_DIR   default ~/mddb-backups-idc03
#   MDDB_RETENTION_KEEP      default 3   (newest-N dated snapshots per bank)
#   MDDB_RETENTION_ARCHIVE   default gdrive:chaba-mddb-archive
#   MDDB_RETENTION_MAX_GB    default 0   (0 = no per-run byte cap)
#   MDDB_RETENTION_RCLONE    default rclone (binary on PATH)
set -euo pipefail

# idc02 keeps rclone in ~/.local/bin, which is not always on the timer's PATH
export PATH="$HOME/.local/bin:$PATH"

DIR="${MDDB_REMOTE_BACKUP_DIR:-$HOME/mddb-backups-idc03}"
KEEP="${MDDB_RETENTION_KEEP:-3}"
ARCHIVE="${MDDB_RETENTION_ARCHIVE:-gdrive:chaba-mddb-archive}"
MAX_GB="${MDDB_RETENTION_MAX_GB:-0}"
RCLONE="${MDDB_RETENTION_RCLONE:-rclone}"
APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1

log() { echo "[$(date '+%F %T')] $*"; }

# bank -> filename prefix. Dated snapshots only: <prefix>-YYYYMMDD-HHMM.db.gz
# (leader bank files are mddb-<date>…, ops mddb-ops-<date>…, cms mddb-cms-<date>…).
declare -A BANK_RE=(
  [mddb]='^mddb-[0-9]{8}-[0-9]{4}\.db\.gz$'
  [mddb-ops]='^mddb-ops-[0-9]{8}-[0-9]{4}\.db\.gz$'
  [mddb-cms]='^mddb-cms-[0-9]{8}-[0-9]{4}\.db\.gz$'
)

[ -d "$DIR" ] || { log "FATAL: $DIR missing"; exit 1; }
command -v "$RCLONE" >/dev/null || { log "FATAL: rclone not on PATH"; exit 1; }

eligible=()
for bank in "${!BANK_RE[@]}"; do
  mapfile -t files < <(cd "$DIR" && ls -1 | grep -E "${BANK_RE[$bank]}" | sort)
  n=${#files[@]}
  for ((i = 0; i < n - KEEP; i++)); do
    [ "$i" -ge 0 ] && eligible+=("$DIR/${files[$i]}")
  done
done

if [ "${#eligible[@]}" -eq 0 ]; then
  log "nothing eligible — every bank within KEEP=$KEEP"
  exit 0
fi

# oldest first; honor per-run byte cap (MAX_GB=0 -> no cap)
process=(); skipped_cap=(); acc=0
while IFS= read -r f; do
  b=$(stat -c %s "$f")
  if [ "$MAX_GB" -gt 0 ] && [ $((acc / 1024 / 1024 / 1024)) -ge "$MAX_GB" ]; then
    skipped_cap+=("$(basename "$f")"); continue
  fi
  acc=$((acc + b)); process+=("$f")
done < <(printf '%s\n' "${eligible[@]}" | sort)

total_bytes=0
for f in "${process[@]}"; do total_bytes=$((total_bytes + $(stat -c %s "$f"))); done
total_gib=$(awk -v b="$total_bytes" 'BEGIN{printf "%.1f", b/1024/1024/1024}')
log "eligible ${#eligible[@]} files; this run: ${#process[@]} files ~${total_gib}GiB -> $ARCHIVE (apply=$APPLY)"
[ ${#skipped_cap[@]} -gt 0 ] && log "deferred by MAX_GB cap: ${skipped_cap[*]}"
[ "$APPLY" = 1 ] || { printf 'DRY: %s\n' "${process[@]}"; exit 0; }

# ---- phase 1: copy every file to the cold archive ----------------------
fail=0
for f in "${process[@]}"; do
  base=$(basename "$f")
  if "$RCLONE" copyto "$f" "$ARCHIVE/$base" >/dev/null; then
    log "archived: $base"
  else
    log "ARCHIVE-FAIL: $base — local copy KEPT"; fail=$((fail + 1))
  fi
done
[ "$fail" -eq 0 ] || log "WARNING: $fail archive copy(ies) failed — those files kept"

# ---- phase 2: delete only size-verified archive copies -----------------
listing=$("$RCLONE" lsl "$ARCHIVE/" 2>/dev/null || true)
deleted=0; kept=0
for f in "${process[@]}"; do
  base=$(basename "$f"); lsize=$(stat -c %s "$f")
  rsize=$(printf '%s\n' "$listing" | awk -v n="$base" '$NF==n {print $1}' | tail -1)
  if [ "${rsize:-0}" = "$lsize" ] && [ "$lsize" -gt 0 ]; then
    rm -f "$f" && deleted=$((deleted + 1)) && log "deleted(local): $base"
  else
    kept=$((kept + 1)); log "KEEP $base — archive copy missing/mismatched"
  fi
done
log "done — archived+deleted $deleted, kept $kept (archive failures $fail)"
[ "$fail" -eq 0 ] && [ "$kept" -eq 0 ]
