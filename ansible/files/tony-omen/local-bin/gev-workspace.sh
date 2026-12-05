#!/bin/bash
# Keep a God's Eye View window parked on the dedicated cast workspace
# (XFCE desktop index 3 = workspace 4) so `tv_action nav gev`
# (tony-omen:workspace:4) streams a LIVE map, not a PNG.
# Stop the window forever with: systemctl --user stop gev-workspace
export DISPLAY="${GEV_DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-/run/user/1000/gdm/Xauthority}"
URL="${GEV_URL:-https://tony-dell.taila0626a.ts.net/apps/gev/}"
WS_IDX="${GEV_WS_IDX:-3}"
PROFILE="$HOME/.config/gev-cast-profile"

google-chrome --user-data-dir="$PROFILE" --app="$URL" --new-window &
pid=$!
trap 'kill "$pid" 2>/dev/null' TERM INT

park() {
  local wid cur
  wid=$(xdotool search --name "God's Eye View" 2>/dev/null | tail -1)
  [ -z "$wid" ] && \
    wid=$(xdotool search --pid "$pid" -onlyvisible 2>/dev/null | tail -1)
  [ -z "$wid" ] && return 0
  wmctrl -i -r "$wid" -b add,maximized_vert,maximized_horz 2>/dev/null
  cur=$(xdotool get_desktop_for_window "$wid" 2>/dev/null)
  [ "$cur" = "$WS_IDX" ] || wmctrl -i -r "$wid" -t "$WS_IDX"
}

# Re-park every 15s while chrome lives — covers slow title set, user
# moves, and window re-creation.
while kill -0 "$pid" 2>/dev/null; do
  park
  sleep 15
done
wait "$pid"
