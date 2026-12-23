#!/bin/sh
# gnome-keyring daemon launcher that auto-unlocks the login keyring.
# Used by BOTH activation paths on XFCE/CRD hosts (no PAM unlock):
#   - systemd socket activation (gnome-keyring-daemon.service drop-in)
#   - dbus activation shadow (~/.local/share/dbus-1/services/org.freedesktop.secrets.service)
# Password comes from ~/.config/secrets/gnome-keyring-unlock.env
# (GNOME_KEYRING_PASSWORD=...), never from the process environment.
set -eu
ENV_FILE="$HOME/.config/secrets/gnome-keyring-unlock.env"
PW=$(sed -n 's/^GNOME_KEYRING_PASSWORD=//p' "$ENV_FILE" | head -1)
if [ -z "$PW" ]; then
    echo "gnome-keyring-secrets-unlock: no password in $ENV_FILE" >&2
    exit 1
fi
printf %s "$PW" | exec /usr/bin/gnome-keyring-daemon "$@" --unlock
