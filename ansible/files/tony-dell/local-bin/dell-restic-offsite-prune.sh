#!/usr/bin/env bash
# Monthly prune of the encrypted restic repo on idc03 (sftp:tony@idc03:restic-offsite)
# — the off-site leg written weekly by dell-restic-offsite-copy.sh.
#
# Retention policy (card idc03-disk-89-mddb-data-93g-backups-68g-a1521b,
# Tony "proceed" 2026-12-12): per (host,tags) snapshot group keep the
# newest KEEP_LAST plus KEEP_WEEKLY weekly snapshots, then repack.
# Grouping matters — a global --keep-last would let tony-dell's high
# snapshot count starve fleet hosts of history.
#
# forget only drops snapshot references (fast); prune does the real
# repack and is the slow leg — run under ionice/nice, it streams over
# sftp. Password lives only on tony-dell
# (~/.config/secrets/restic-offsite.env) — never copy it to idc03.
set -uo pipefail
LOG="$HOME/var/log/dell-restic-offsite-prune.log"; mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

OFFSITE="sftp:tony@idc03:restic-offsite"
KEEP_LAST="${RESTIC_OFFSITE_KEEP_LAST:-4}"
KEEP_WEEKLY="${RESTIC_OFFSITE_KEEP_WEEKLY:-4}"
RESTIC_PASSWORD=$(grep ^RESTIC_PASSWORD= "$HOME/.config/secrets/restic-offsite.env" | cut -d= -f2-)
[ -n "$RESTIC_PASSWORD" ] || { echo "FATAL: no RESTIC_PASSWORD in restic-offsite.env"; exit 1; }
export RESTIC_PASSWORD

echo "--- forget: group-by host,tags keep-last $KEEP_LAST keep-weekly $KEEP_WEEKLY"
if ! ionice -c3 nice -n 10 restic -r "$OFFSITE" forget \
    --group-by host,tags --keep-last "$KEEP_LAST" --keep-weekly "$KEEP_WEEKLY"; then
  echo "FATAL: restic forget failed — prune skipped (repo untouched)"
  exit 1
fi

echo "--- prune (repack unreferenced data)"
ionice -c3 nice -n 10 restic -r "$OFFSITE" prune
echo "=== $(date -Is) done rc=$? ==="
