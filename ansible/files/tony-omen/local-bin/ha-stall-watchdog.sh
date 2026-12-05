#!/bin/bash
# Watchdog: probe HA REST every 15s. On >=60s continuous stall, queue
# profiler stack dumps — they execute the moment the event loop thaws
# and show what it was doing when it froze.
TOKEN=$(grep -oP "(?:HASS_TOKEN|HOME_ASSISTANT_TOKEN|HA_LONG_LIVED_TOKEN)=\K.*" ~/.config/secrets/home-assistant-token.env)
URL="http://127.0.0.1:8123/api/"
SVC="http://127.0.0.1:8123/api/services/profiler"
fails=0
while sleep 15; do
  if curl -sf -m 20 -H "Authorization: Bearer $TOKEN" "$URL" >/dev/null 2>&1; then
    fails=0
    continue
  fi
  fails=$((fails+1))
  if [ "$fails" -ge 4 ]; then
    logger -t ha-stall-watchdog "HA API stalled ${fails}x15s — queueing profiler dumps"
    for svc in log_current_tasks log_thread_frames log_event_loop_scheduled dump_sockets; do
      curl -s -m 5 -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
        -d "{}" "$SVC/$svc" >/dev/null 2>&1
    done
    fails=0   # re-arm after a burst; next stall re-triggers
    sleep 120 # avoid spamming during a prolonged outage
  fi
done
