#!/bin/bash
# playlive-chrome-launch.sh — ExecStart wrapper for playlive-chrome.service.
#
# Modes:
#   default        headed — picks a live X display (systemd --user has no
#                  DISPLAY; override with CDP_DISPLAY). A window is visible
#                  on the session desktop — needed for one-time Google
#                  sign-in and easiest Colab UI debugging.
#   CDP_HEADLESS=1 headless=new — no display needed at all; use once the
#                  profile is signed in (drop-in override for always-on
#                  lanes where no X session may exist).
#   CDP_START_URL   initial tab URL (default about:blank) — e.g. a
#                  logged-in ops page the lane wants warm at every start.
#
# --password-store=gnome-libsecret is REQUIRED, not optional.
# Chrome >=150 os_crypt defaults to the xdg-desktop-portal "Secret"
# backend; on XFCE/CRD sessions the portal never starts (gtk backend
# needs DISPLAY, absent from systemd --user env) -> prev_init_success:
# false -> falls back to an unstable key -> cookies (incl. Google
# sign-in) die on every Chrome restart (verified 2026-12-06,
# tony-macbook). gnome-libsecret talks to org.freedesktop.secrets
# directly — no display needed — and stores 'Chrome Safe Storage' in
# the login keyring, so the session must have that keyring UNLOCKED
# (see chrome-keyring-unlock notes / xfce-portals.conf).
#
# Display probe order covers physical (:0/:1), Xorg-on-:20+
# (chrome-remote-desktop sessions) and common alternates.

set -u

HEADLESS=0
[ "${CDP_HEADLESS:-0}" = "1" ] && HEADLESS=1

if [ "$HEADLESS" -eq 0 ]; then
    if [ -n "${CDP_DISPLAY:-}" ]; then
        export DISPLAY="$CDP_DISPLAY"
    elif [ -z "${DISPLAY:-}" ]; then
        for d in :0 :1 :20 :21 :22 :23 :24; do
            if [ -S "/tmp/.X11-unix/X${d#:}" ]; then
                DISPLAY="$d"
                break
            fi
        done
        export DISPLAY
    fi

    if [ -z "${DISPLAY:-}" ]; then
        echo "playlive-chrome-launch: no X display found (set CDP_DISPLAY or CDP_HEADLESS=1)" >&2
        exit 1
    fi
fi

mkdir -p /tmp/playlive-chrome-cache /tmp/playlive-chrome-media

ARGS=(
    --disable-gpu
    --password-store=gnome-libsecret
    --remote-debugging-port="${CDP_PORT:-9228}"
    --remote-debugging-address=127.0.0.1
    --user-data-dir="$HOME/.config/playlive-chrome"
    --disk-cache-dir=/tmp/playlive-chrome-cache
    --media-cache-dir=/tmp/playlive-chrome-media
    --no-first-run
    --no-default-browser-check
    --disable-default-apps
    --disable-sync
)

if [ "$HEADLESS" -eq 1 ]; then
    ARGS+=(--headless=new)
fi

exec /usr/bin/google-chrome-stable "${ARGS[@]}" "${CDP_START_URL:-about:blank}"
