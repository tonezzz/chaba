#!/bin/bash
# chrome-cdp-open.sh — BROWSER= helper for colab-mcp and other tools that
# call Python's webbrowser.open_*().
#
# Routes the URL into the CDP/automation Chrome by user-data-dir: Chrome's
# singleton is per-profile, so when playlive-chrome.service (or any
# automation Chrome) is already running with this profile, the URL opens a
# tab inside it — reachable via CDP for playlive clicks. When no instance
# is running, this launches a normal browser window with the automation
# profile (Google login already inside) so the link still works and the
# user can click manually.
#
# Deploy target: ~/.local/bin/chrome-cdp-open.sh
# Consumed as:   env BROWSER=/home/tony/.local/bin/chrome-cdp-open.sh
# (Python webbrowser treats a BROWSER entry containing a path as a command
# and appends the URL — verified 2026-12-06.)

set -euo pipefail

PROFILE_DIR="${CHROME_CDP_PROFILE:-$HOME/.config/playlive-chrome}"

exec /usr/bin/google-chrome \
    --user-data-dir="$PROFILE_DIR" \
    --no-first-run \
    --no-default-browser-check \
    "$@"
