#!/usr/bin/env bash
# dell-restic-backup.sh <critical|home|lab> — tiered backup to /dell-backup/restic
set -euo pipefail
MODE="${1:?usage: $0 critical|home|lab}"
LOG="$HOME/var/log/dell-restic-$MODE.log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) $MODE start ==="

mountpoint -q /dell-backup || { echo "ABORT: /dell-backup not mounted"; exit 1; }

case "$MODE" in
  critical)
    PATHS=(
      "$HOME/.config/secrets" "$HOME/.config/systemd" "$HOME/.config/devin"
      "$HOME/.config/containers" "$HOME/.config/go" "$HOME/.local/bin" "$HOME/bin"
      "$HOME/.ssh" /var/backups/dell-etc-snapshot.tar.gz
    )
    EXCLUDES=(--exclude-caches
      --exclude "containers/mddb/data" --exclude "containers/postgres/data"
      --exclude "containers/weaviate/data")
    TAGS="--tag critical"
    ;;
  home)
    PATHS=("$HOME")
    EXCLUDES=(--one-file-system --exclude-caches
      --exclude "GoogleDrive" --exclude ".cache" --exclude "node_modules"
      --exclude "go/pkg" --exclude ".local/share/containers"
      --exclude ".vscode" --exclude "snap"
      --exclude "containers/mddb/data" --exclude "containers/postgres/data"
      --exclude "containers/weaviate/data" --exclude "/etc/ufw" --exclude "/etc/xrdp"
      --exclude "$HOME/.config/containers/mddb/data"
      --exclude "$HOME/.config/containers/postgres/data"
      --exclude "$HOME/.config/containers/weaviate/data"
      --exclude "$HOME/.local/share/chaba/retired")
    TAGS="--tag home"
    ;;
  lab)
    PATHS=("$HOME/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
    EXCLUDES=(--exclude-caches)
    TAGS="--tag lab"
    ;;
  *) echo "bad mode $MODE"; exit 2 ;;
esac

ionice -c3 nice -n10 restic backup "${PATHS[@]}" "${EXCLUDES[@]}" $TAGS
restic snapshots --latest 1 --tag "$MODE" | tail -3

case "$MODE" in
  critical) restic forget --tag critical --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune ;;
  home)     restic forget --tag home     --keep-last 4 --keep-monthly 6 --prune ;;
  lab)      restic forget --tag lab      --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune ;;
esac
echo "=== $(date -Is) $MODE done ==="
