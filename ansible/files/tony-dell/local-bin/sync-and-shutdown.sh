#!/bin/bash
LOGFILE="/var/log/sync-shutdown.log"
DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u tony)/bus \
  sudo -u tony notify-send "Sync & Shutdown" "Syncing to HDD, please wait..." -i system-shutdown 2>/dev/null
echo "[$(date)] Starting sync..." >> "$LOGFILE"
/usr/bin/rsync -av --delete \
  --exclude=".local/share/gvfs-metadata" \
  --exclude="snap/*/common" \
  --exclude="snap/*/current" \
  /home/tony/ /media/storage/backup/ >> "$LOGFILE" 2>&1
echo "[$(date)] Sync done. Shutting down." >> "$LOGFILE"
/usr/sbin/shutdown -h now
