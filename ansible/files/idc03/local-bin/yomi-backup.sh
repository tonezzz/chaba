#!/bin/bash
set -e
DATE=$(date +%Y%m%d-%H%M%S)
DST=/home/tony/.config/containers/postgres/backups
mkdir -p "$DST"

# Backup target host; defaults to tony-omen, override with BACKUP_HOST
BACKUP_HOST=${BACKUP_HOST:-tony-omen}
BACKUP_USER=${BACKUP_USER:-tony}

# Dump chaba DB from the local pgvector container
podman exec chaba-postgres-16 pg_dump -h 127.0.0.1 -U chaba -d chaba -Fc -f /tmp/chaba-${DATE}.dump
podman cp chaba-postgres-16:/tmp/chaba-${DATE}.dump "$DST/chaba-latest.dump"

# Ensure backup directory on target exists and copy
ssh -o BatchMode=yes -o ConnectTimeout=10 "$BACKUP_USER@$BACKUP_HOST" 'mkdir -p /home/tony/backups/yomi'
rsync -avz --delete "$DST/chaba-latest.dump" "$BACKUP_USER@$BACKUP_HOST:/home/tony/backups/yomi/"

# Sync the local yomi SQLite + LINE session data to target
rsync -avz --delete /home/tony/.local/share/yomi/ "$BACKUP_USER@$BACKUP_HOST:/home/tony/backups/yomi-data/"

echo "yomi backup completed at $DATE to $BACKUP_HOST"

