#!/bin/bash
# chrome-cdp-profile.sh — clone the default Chrome profile into a named
# CDP/automation profile so Google login carries over.
#
# Chrome >=136 refuses --remote-debugging-port on the default user-data-dir
# ("DevTools remote debugging requires a non-default data directory"). The
# fleet workaround (learned 2026-09-17 on tony-omen as ~/.config/
# google-chrome-debug, codified here 2026-12-06 for the playlive-chrome
# lane): rsync Default/ minus regenerable state + 'Local State' (os_crypt
# key reference). Cookies decrypt via the same OS keyring, so the Google
# login carries over at clone time. Logins done in the DEFAULT profile
# AFTER the clone do NOT propagate — re-login inside the automation Chrome
# if a session expires (the profile is persistent, so it sticks).
#
# UPDATE 2026-12-06 (Chrome 158, tony-macbook): the clone carries profile
# metadata + account info but NOT a working Google session — os_crypt
# portal binds the cookie key per user-data-dir, so cloned cookies are
# undecryptable (verified: myaccount.google.com redirects to sign-in in
# both headless and headed clones). One sign-in inside the automation
# Chrome is required once per host; afterwards the session persists in
# the clone's own key. Do NOT re-clone over a signed-in profile unless
# the sign-in is stale (--force backs it up first).
#
# Usage: chrome-cdp-profile.sh [profile-name] [--force|--check]
#   profile-name  dir under ~/.config (default: playlive-chrome)
#   --force       re-sync from the default profile (backs up the old clone
#                 to <target>.pre-force-<ts> first — use only when the
#                 automation profile's login is stale)
#   --check       report state only (exit 0 ok / 1 missing)

set -euo pipefail

PROFILE_NAME="playlive-chrome"
FORCE=0
CHECK=0

for arg in "$@"; do
    case "$arg" in
        --force) FORCE=1 ;;
        --check) CHECK=1 ;;
        -*) echo "unknown flag: $arg" >&2; exit 2 ;;
        *) PROFILE_NAME="$arg" ;;
    esac
done

SRC_PROFILE="$HOME/.config/google-chrome"
DBG_DIR="$HOME/.config/$PROFILE_NAME"
MARKER="$DBG_DIR/.chaba-clone-marker"

if [[ ! -f "$SRC_PROFILE/Default/Preferences" ]]; then
    echo "SKIP: no default Chrome profile at $SRC_PROFILE/Default" >&2
    exit $([[ $CHECK -eq 1 ]] && echo 1 || echo 0)
fi

if [[ -f "$MARKER" && $FORCE -eq 0 ]]; then
    echo "OK: $PROFILE_NAME already cloned ($DBG_DIR)"
    exit 0
fi

if [[ $CHECK -eq 1 ]]; then
    echo "MISSING: $DBG_DIR not cloned yet"
    exit 1
fi

if [[ -f "$MARKER" && $FORCE -eq 1 ]]; then
    BK="$DBG_DIR.pre-force-$(date +%Y%m%d-%H%M%S)"
    cp -a "$DBG_DIR" "$BK" 2>/dev/null || true
    echo "backup of previous clone -> $BK"
fi

mkdir -p "$DBG_DIR"

# Exclude set proven on tony-omen 2026-09-17. 'File System' (OPFS),
# Service Worker ScriptCache, cache dirs and session-restore files are
# Chrome-internal state — copying them wedges the clone or restores
# frozen tabs (which hangs CDP page enumeration; see AGENTS.md
# chrome-devtools-mcp notes).
rsync -a --delete \
    --exclude='File System' \
    --exclude='Service Worker' \
    --exclude='Cache' \
    --exclude='Code Cache' \
    --exclude='GPUCache' \
    --exclude='Crashpad' \
    --exclude='blob_storage' \
    --exclude='Sessions' \
    --exclude='Current Session' \
    --exclude='Current Tabs' \
    --exclude='Last Session' \
    --exclude='Last Tabs' \
    "$SRC_PROFILE/Default/" "$DBG_DIR/Default/"

if [[ -f "$SRC_PROFILE/Local State" ]]; then
    cp -a "$SRC_PROFILE/Local State" "$DBG_DIR/Local State"
fi

printf 'cloned-from: %s\ncloned-at: %s\n' "$SRC_PROFILE" "$(date -Is)" > "$MARKER"
echo "OK: cloned $SRC_PROFILE -> $DBG_DIR"
