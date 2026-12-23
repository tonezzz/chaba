#!/usr/bin/env bash
# audit-cast.sh — host-side runaway guard for the TV cast pipeline.
# Runs via audit-cast.timer (every 5 min). Independent of HA automations —
# if the HA automation engine wedges, this still fires.
#
# Checks:
#   1. Leaked ffmpeg streams   — cast-desktop ffmpeg procs >2 or huge CPU
#   2. cast-browser memory     — chromium RSS over threshold
#   3. Orphan helpers          — x11vnc/websockify procs outside a known unit
#   4. Timer/display mismatch  — cast-ha-panel.timer active while tv_display=off
#   5. cast_enabled off        — nothing should be casting; kill leftovers
#
# Actions: stop/kill only cast-scoped units & procs, log, notify HA.
# NEVER touches unrelated processes or the TV power plug (manual runbook only).
set -uo pipefail

LOG="$HOME/.local/share/cast-audit.log"
mkdir -p "$(dirname "$LOG")"
say() { echo "$(date '+%F %T') $*" >>"$LOG"; }

HA_BASE="http://127.0.0.1:8123"
# shellcheck disable=SC1091
source "$HOME/.config/secrets/nodered-ha.env"
TOKEN="${HASS_TOKEN:?HASS_TOKEN not set in secrets file}"

ha_state() {
  curl -sf -m 5 -H "Authorization: Bearer ${TOKEN}" \
    "${HA_BASE}/api/states/$1" 2>/dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["state"])' 2>/dev/null
}

notify() {
  curl -sf -m 8 -X POST -H "Authorization: Bearer ${TOKEN}" \
    -H "Content-Type: application/json" \
    -d "{\"title\":\"cast audit\",\"message\":\"$1\",\"notification_id\":\"cast_audit\"}" \
    "${HA_BASE}/api/services/persistent_notification/create" >/dev/null 2>&1 || true
}

ACTIONS=0
act() { say "ACTION: $*"; ACTIONS=$((ACTIONS+1)); }

# --- 1. leaked ffmpeg ------------------------------------------------------
FF_PIDS=$(pgrep -f 'ffmpeg.*(8554|desktop|crop)' 2>/dev/null || true)
FF_COUNT=$(echo "${FF_PIDS:-}" | grep -c . || true)
FF_UNITS=$(systemctl --user list-units --no-legend --plain --state=active \
    'cast-desktop*' 2>/dev/null | wc -l)
if [ "$FF_COUNT" -gt 0 ] && [ "$FF_UNITS" -eq 0 ]; then
  act "ffmpeg procs running with no cast-desktop unit — killing ($FF_COUNT)"
  echo "$FF_PIDS" | xargs -r kill 2>/dev/null || true
fi
for P in $FF_PIDS; do
  CPU=$(ps -o %cpu= -p "$P" 2>/dev/null | tr -d ' ' || echo 0)
  if [ "${CPU%.*}" -gt 150 ] 2>/dev/null; then
    act "ffmpeg pid $P at ${CPU}% CPU — killing"
    kill "$P" 2>/dev/null || true
  fi
done

# --- 2. cast-browser liveness ------------------------------------------------
# moved to tony-omen 2026-09-29; the local :8799 is cast-browser-proxy.service
# (restarter lives on omen — restarting a phantom local unit crash-loops on
# EADDRINUSE, observed 2026-09-30)
if ! curl -sf -m 5 http://127.0.0.1:8799/state >/dev/null 2>&1; then
  act "cast-browser proxy :8799 not answering — restarting proxy"
  systemctl --user restart cast-browser-proxy.service 2>/dev/null || true
fi

# --- 3. orphan helpers ------------------------------------------------------
for P in $(pgrep -f 'x11vnc|websockify' 2>/dev/null || true); do
  CG=$(cat "/proc/$P/cgroup" 2>/dev/null || true)
  case "$CG" in
    *cast*|*vms*|*websockify*) : ;;                       # owned by a unit
    *) act "orphan helper pid $P ($(ps -o comm= -p $P)) — killing"
       kill "$P" 2>/dev/null || true ;;
  esac
done

# --- 4/5. display/timer/kill-switch consistency -----------------------------
DISPLAY=$(ha_state input_select.tv_display)
ENABLED=$(ha_state input_boolean.cast_enabled)
TIMER_ON=$(systemctl --user is-active cast-ha-panel.timer 2>/dev/null || echo inactive)

if [ "$DISPLAY" = "off" ] && [ "$TIMER_ON" = "active" ]; then
  # Timer is harmless-but-noisy when display=off: leave running (it exits early),
  # just make sure no desktop stream lingers.
  LEAK=$(systemctl --user list-units --no-legend --plain --state=active 'cast-desktop*' 2>/dev/null | wc -l)
  if [ "$LEAK" -gt 0 ]; then
    act "tv_display=off but $LEAK cast-desktop unit(s) active — stopping"
    systemctl --user stop 'cast-desktop*' 2>/dev/null || true
  fi
fi

if [ "$ENABLED" != "on" ]; then
  LEAK=$(systemctl --user list-units --no-legend --plain --state=active 'cast-desktop*' 'cast-ha-page*' 2>/dev/null | wc -l)
  if [ "$LEAK" -gt 0 ]; then
    act "cast_enabled=off but $LEAK cast unit(s) active — stopping"
    systemctl --user stop 'cast-desktop*' 'cast-ha-page*' 2>/dev/null || true
  fi
fi

# --- 6. camera source observability (go2rtc consumers) ----------------------
CAM_CONS="-"
if [ "$DISPLAY" = "camera" ]; then
  CAM=$(ha_state input_select.tv_camera)
  CAM="${CAM#camera.}"
  CAM_CONS=$(curl -sf -m 5 http://127.0.0.1:1984/api/streams 2>/dev/null \
    | python3 -c "import json,sys
d=json.load(sys.stdin)
best=max((len(v.get('consumers') or []) for n,v in d.items() if n=='$CAM' or n.startswith('$CAM'+'_')), default=-1)
print(best)" 2>/dev/null || echo "?")
  if [ "$CAM_CONS" = "0" ]; then
    say "WARN: $CAM has 0 go2rtc consumers while tv_display=camera — cast likely showing black"
  fi
fi

if [ "$ACTIONS" -gt 0 ]; then
  say "done — $ACTIONS action(s) taken"
  notify "audit-cast took $ACTIONS action(s); see ~/.local/share/cast-audit.log"
else
  say "ok — display=$DISPLAY enabled=$ENABLED ffmpeg=$FF_COUNT cam_consumers=$CAM_CONS"
fi
exit 0
