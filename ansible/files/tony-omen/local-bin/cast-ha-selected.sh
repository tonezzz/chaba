#!/usr/bin/env bash
# cast-ha-selected.sh — read input_select.tv_display on tony-ha and cast the
# selected view (dashboard key, 'panel', or 'camera'). 'off' skips.
# Called by cast-ha-panel.timer every minute.
set -euo pipefail

HA_BASE="http://127.0.0.1:8123"
PV_TIMER="ha-card-snapshot.timer"

# shellcheck disable=SC1091
source "$HOME/.config/secrets/nodered-ha.env"
TOKEN="${HASS_TOKEN:?HASS_TOKEN not set in secrets file}"

ha_state() {
  curl -sf -m 5 -H "Authorization: Bearer ${TOKEN}" \
    "${HA_BASE}/api/states/$1" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["state"])' 2>/dev/null
}

stop_desktop() {
  systemctl --user list-units --no-legend --plain --state=active \
      'cast-desktop@*.service' 'cast-desktop-crop@*.service' 2>/dev/null \
    | awk '{print $1}' \
    | grep -E '^cast-desktop' \
    | xargs -r -I {} timeout 10 systemctl --user stop {} 2>/dev/null || true
}

# Refresh pv1.png (home/overview) only while a dashboard view is being cast.
pv_timer() { systemctl --user "$1" "$PV_TIMER" >/dev/null 2>&1 || true; }

# Managed kill switch (packages/cast-safety.yaml): when cast_enabled is off,
# no managed cast path runs. Still clean up our desktop streams.
if [ "$(ha_state input_boolean.cast_enabled)" != "on" ]; then
  echo "cast_enabled is off — managed casting disabled"
  stop_desktop
  pv_timer stop
  exit 0
fi

SELECTED="$(ha_state input_select.tv_display)"
SELECTED="${SELECTED:-off}"

case "$SELECTED" in
  off|unavailable|unknown)
    echo "tv display: $SELECTED — stopping desktop stream if any"
    stop_desktop
    pv_timer stop
    exit 0
    ;;
  camera)
    stop_desktop
    pv_timer stop
    CAM="$(ha_state input_select.tv_camera)"
    CAM="${CAM:-camera.ip_cam_65}"
    # Source check: don't cast a camera HA can't reach (black screen).
    CAM_STATE="$(ha_state "$CAM")"
    if [ "$CAM_STATE" = "unavailable" ] || [ "$CAM_STATE" = "unknown" ]; then
      echo "tv camera $CAM is $CAM_STATE — skipping cast"
      exit 0
    fi
    curl -s -o /dev/null -w "camera cast ($CAM):%{http_code}\n" -X POST \
      -H "Authorization: Bearer ${TOKEN}" -H "Content-Type: application/json" \
      -d "{\"entity_id\":\"${CAM}\",\"media_player\":\"media_player.tony_tv_cast\",\"format\":\"hls\"}" \
      "${HA_BASE}/api/services/camera/play_stream"
    exit 0
    ;;
  *)
    stop_desktop
    pv_timer start
    # Prefer the persistent browser service (fast, voice-navigable);
    # fall back to a one-shot Playwright render if it is down.
    if curl -sf -m 3 "http://127.0.0.1:8799/tick?key=${SELECTED}" >/dev/null 2>&1; then
      exit 0
    fi
    exec "$HOME/.local/bin/cast-ha-page.sh" "$SELECTED" "$SELECTED"
    ;;
esac
