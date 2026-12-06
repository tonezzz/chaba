#!/usr/bin/env bash
# TEMPORARY overnight guard (2026-12-05, card OPS-1809 pending Tony decision).
# Probes LiteLLM liveliness; after 2 consecutive failures restarts the
# service, max 8 auto-restarts per day. MEM-1879 (2026-12-06): also preempts
# the cgroup swap.max SIGKILL with a graceful restart at ~2.6G swap, on a
# separate budget so swap-churn cannot burn the wedge-recovery restarts.
# Stopgap until the permanent watchdog decision lands.
# Remove: systemctl --user disable --now litellm-liveliness-guard.timer
set -u
URL="http://100.102.134.91:4000/health/liveliness"
STATE_DIR="$HOME/.local/state/litellm-guard"
STATE="$STATE_DIR/state"
SWAP_STATE="$STATE_DIR/swap-state"
CG_SWAP="/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/litellm.service/memory.swap.current"
MAX_RESTARTS=8
SWAP_MAX_RESTARTS=48
SWAP_RESTART_THRESHOLD=2800000000
FAIL_THRESHOLD=2
mkdir -p "$STATE_DIR"
today=$(date +%F)
fails=0; restarts=0
[ -f "$STATE" ] && . "$STATE"
[ "${state_date:-}" = "$today" ] || restarts=0
swap_restarts=0; swap_date=""
[ -f "$SWAP_STATE" ] && . "$SWAP_STATE"
[ "$swap_date" = "$today" ] || swap_restarts=0
swap_now=$(cat "$CG_SWAP" 2>/dev/null || echo 0)
if [ "$swap_now" -gt "$SWAP_RESTART_THRESHOLD" ]; then
  if [ "$swap_restarts" -ge "$SWAP_MAX_RESTARTS" ]; then
    echo "$(date -Is) SWAP-ALERT-ONLY: $swap_restarts preemptive restarts today, swap=${swap_now}B"
    exit 1
  fi
  systemctl --user restart litellm.service
  rc=$?
  swap_restarts=$((swap_restarts + 1))
  echo "$(date -Is) swap-preempt restart litellm.service rc=$rc swap=${swap_now}B (#$swap_restarts today)"
  printf "swap_date=%s\nswap_restarts=%s\n" "$today" "$swap_restarts" > "$SWAP_STATE"
  exit $rc
fi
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
