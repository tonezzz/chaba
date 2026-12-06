#!/usr/bin/env bash
# TEMPORARY overnight guard (2026-12-05, card OPS-1809 pending Tony decision).
# Probes LiteLLM liveliness; after 2 consecutive failures restarts the
# service, max 3 auto-restarts per day. Stopgap until the permanent
# watchdog decision lands. Remove: systemctl --user disable --now litellm-liveliness-guard.timer
set -u
URL="http://100.102.134.91:4000/health/liveliness"
STATE_DIR="$HOME/.local/state/litellm-guard"
STATE="$STATE_DIR/state"
MAX_RESTARTS=8
FAIL_THRESHOLD=2
mkdir -p "$STATE_DIR"
today=$(date +%F)
fails=0; restarts=0
[ -f "$STATE" ] && . "$STATE"
[ "${state_date:-}" = "$today" ] || restarts=0
if curl -sf --max-time 10 -o /dev/null "$URL"; then
  echo "$(date -Is) liveliness OK"
  printf "state_date=%s\nfails=0\nrestarts=%s\n" "$today" "$restarts" > "$STATE"
  exit 0
fi
fails=$((fails + 1))
echo "$(date -Is) liveliness FAIL ($fails consecutive)"
if [ "$fails" -lt "$FAIL_THRESHOLD" ]; then
  printf "state_date=%s\nfails=%s\nrestarts=%s\n" "$today" "$fails" "$restarts" > "$STATE"
  exit 0
fi
if [ "$restarts" -ge "$MAX_RESTARTS" ]; then
  echo "$(date -Is) ALERT-ONLY: $restarts restarts today, not restarting again"
  printf "state_date=%s\nfails=%s\nrestarts=%s\n" "$today" "$fails" "$restarts" > "$STATE"
  exit 1
fi
systemctl --user restart litellm.service
rc=$?
fails=0; restarts=$((restarts + 1))
echo "$(date -Is) restarted litellm.service rc=$rc (restart #$restarts today)"
printf "state_date=%s\nfails=%s\nrestarts=%s\n" "$today" "$fails" "$restarts" > "$STATE"
exit $rc
