#!/usr/bin/env bash
# wake-screens-on-activity.sh — reset remote screen savers when local
# activity resumes on this host (tony-omen) after an idle gap.
#
# Runs every ~20s via wake-screens.timer (systemd --user).
# Logic: compare xprintidle between runs — if the previous sample showed
# the operator away (>= AWAY_MS) and the current sample shows active
# input (< ACTIVE_MS), send `xset s reset` to each remote display.
# `xset s reset` un-blanks an X screen saver blank and is a no-op if the
# screen is already on. Cooldown prevents ssh chatter while typing.
#
# Env:
#   WAKE_TARGETS   space-separated "name|ssh-alias|display|xauthority"
#   AWAY_MS        idle needed before a return counts as "back" (60000)
#   ACTIVE_MS      current idle below this = active (3000)
#   COOLDOWN_S     min seconds between remote wake batches (45)
set -uo pipefail

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/wake-screens"
mkdir -p "$STATE_DIR"
PREV_FILE="$STATE_DIR/last-idle-ms"
LAST_WAKE_FILE="$STATE_DIR/last-wake"

AWAY_MS="${AWAY_MS:-60000}"
ACTIVE_MS="${ACTIVE_MS:-3000}"
COOLDOWN_S="${COOLDOWN_S:-45}"

TARGETS="${WAKE_TARGETS:-tony-dell|tony-dell|:1|/run/user/1000/gdm/Xauthority}"

IDLE_MS=$(DISPLAY=:0 xprintidle 2>/dev/null) || exit 0
case "$IDLE_MS" in ''|*[!0-9]*) exit 0;; esac

prev=0
[ -f "$PREV_FILE" ] && prev=$(cat "$PREV_FILE" 2>/dev/null || echo 0)
echo "$IDLE_MS" > "$PREV_FILE"

# was away, now active?
if [ "$prev" -ge "$AWAY_MS" ] && [ "$IDLE_MS" -lt "$ACTIVE_MS" ]; then
    now=$(date +%s)
    last=0
    [ -f "$LAST_WAKE_FILE" ] && last=$(cat "$LAST_WAKE_FILE" 2>/dev/null || echo 0)
    [ $((now - last)) -lt "$COOLDOWN_S" ] && exit 0
    echo "$now" > "$LAST_WAKE_FILE"

    for spec in $TARGETS; do
        name=${spec%%|*}; rest=${spec#*|}
        host=${rest%%|*}; rest=${rest#*|}
        disp=${rest%%|*}; xauth=${rest#*|}
        ssh -o BatchMode=yes -o ConnectTimeout=4 "$host" \
            "DISPLAY=$disp XAUTHORITY=$xauth xset -display $disp s reset" \
            >/dev/null 2>&1 \
            && echo "$(date -Is) woke $name ($disp)" || true
    done
fi
exit 0
