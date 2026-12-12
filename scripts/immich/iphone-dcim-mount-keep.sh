#!/usr/bin/env bash
# Keep the gvfs gphoto2 mount alive for the iPhone — gvfs does NOT
# auto-mount PTP after boot/login (learned 2026-12-12: sync stalled
# ~3.5h until manual `gio mount`). Cheap loop: probe every 30s, mount
# via the URI advertised by `gio mount -l` when absent.
set -u
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/1000}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/1000/bus}"
GVFS=/run/user/1000/gvfs
while true; do
  if ! find "$GVFS" -maxdepth 1 -type d -name 'gphoto2:host=*' 2>/dev/null | grep -q .; then
    uri=$(gio mount -l 2>/dev/null | grep -oE 'gphoto2://[^/" ]+' | head -1)
    if [ -n "$uri" ]; then
      echo "$(date -Is) mounting $uri"
      gio mount "$uri" >/dev/null 2>&1
    fi
  fi
  sleep 30
done
