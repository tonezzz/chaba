#!/bin/bash
LOGFILE="/var/log/sync-shutdown.log"
DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u tony)/bus \
  sudo -u tony notify-send "Sync Now" "Syncing to HDD, please wait..." -i emblem-synchronizing 2>/dev/null
echo "[$(date)] Starting manual sync..." >> "$LOGFILE"
/usr/bin/rsync -av --delete \
  --exclude=".local/share/gvfs-metadata" \
  --exclude="snap/*/common" \
  --exclude="snap/*/current" \
  /home/tony/ /media/storage/backup/ >> "$LOGFILE" 2>&1
DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u tony)/bus \
  sudo -u tony notify-send "Sync Now" "Sync complete!" -i emblem-default 2>/dev/null
echo "[$(date)] Manual sync done." >> "$LOGFILE"
