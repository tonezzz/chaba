#!/usr/bin/env bash
# colab-serve-heartbeat.sh — Drive-side liveness for the colab-serve lane
# (OPS-3181). Launched by colab-serve-connect.mjs after a successful
# revive; writes queue/runtime-sessions/serve-<host>.json every 60s so
# the lane arbiter (and fleet status tools) can see serve-lane state
# without probing the idc03 tunnel — the HTTP probe stays as secondary.
#
# Record shape:
#   {"kind":"serve-worker","host":..,"ts":epoch,"alive":true,"models":[..]}
#   {"kind":"serve-worker","host":..,"ts":epoch,"alive":false}   (tunnel
#    down but process still watching — kernel may still hold the GPU)
#
# Exits after HB_MISS_MAX consecutive probe failures so a dead tunnel
# stops refreshing the record (staleness = lane gone). A stale record +
# dead probe is what triggers the next serve revive.
#
# Env: SERVE_TUNNEL_TAGS (default the :11448 probe), NEST_REMOTE
# (default gdrive:ada-nest), HB_INTERVAL_S (60), HB_MISS_MAX (5),
# HB_HOST (default `hostname -s`).
set -u

TAGS="${SERVE_TUNNEL_TAGS:-http://100.102.134.91:11448/api/tags}"
NEST="${NEST_REMOTE:-gdrive:ada-nest}"
INTERVAL="${HB_INTERVAL_S:-60}"
MISS_MAX="${HB_MISS_MAX:-5}"
HOST="${HB_HOST:-$(hostname -s 2>/dev/null || hostname)}"
REC="$NEST/queue/runtime-sessions/serve-${HOST}.json"
RCLONE="${RCLONE:-rclone}"
command -v "$RCLONE" >/dev/null 2>&1 || RCLONE="$HOME/.local/bin/rclone"

miss=0
while :; do
  models="$(curl -sf -m 8 "$TAGS" 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(",".join(m.get("name", "?") for m in d.get("models", [])))
except Exception:
    pass')"
  ts="$(python3 -c 'import time; print(int(time.time()))')"
  if [ -n "$models" ]; then
    miss=0
    rec="$(python3 -c 'import json,sys; print(json.dumps({"kind":"serve-worker","host":sys.argv[1],"ts":int(sys.argv[2]),"alive":True,"models":sys.argv[3].split(",") if sys.argv[3] else [],"source":"colab-serve-heartbeat"}))' "$HOST" "$ts" "$models")"
  else
    miss=$((miss + 1))
    [ "$miss" -gt "$MISS_MAX" ] && exit 0
    rec="$(python3 -c 'import json,sys; print(json.dumps({"kind":"serve-worker","host":sys.argv[1],"ts":int(sys.argv[2]),"alive":False,"source":"colab-serve-heartbeat"}))' "$HOST" "$ts")"
  fi
  printf '%s\n' "$rec" | "$RCLONE" rcat "$REC" >/dev/null 2>&1 || true
  sleep "$INTERVAL"
done
