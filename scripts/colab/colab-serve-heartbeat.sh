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
#
# Usage accounting (2026-12-25, colab-quota rate card): each loop tick
# adds INTERVAL to a local cumulative gpu_s — sidecar-alive time is the
# best available proxy for accelerator-connected serve time (the runtime
# burns CCU while connected regardless of tunnel state). Every
# USAGE_FLUSH_S of accumulated time the cumulative figure is rcat'd to
# queue/serve-usage/serve-<host>-<yyyymm>.json — one file per host per
# month, overwrite-safe because the counter is local-authoritative.
set -u

TAGS="${SERVE_TUNNEL_TAGS:-http://100.102.134.91:11448/api/tags}"
NEST="${NEST_REMOTE:-gdrive:ada-nest}"
INTERVAL="${HB_INTERVAL_S:-60}"
MISS_MAX="${HB_MISS_MAX:-5}"
FLUSH_S="${USAGE_FLUSH_S:-600}"
HOST="${HB_HOST:-$(hostname -s 2>/dev/null || hostname)}"
REC="$NEST/queue/runtime-sessions/serve-${HOST}.json"
USAGE_LOCAL="$HOME/.local/state/colab-serve-usage-${HOST}.json"
USAGE_REMOTE_DIR="$NEST/queue/serve-usage"
RCLONE="${RCLONE:-rclone}"
command -v "$RCLONE" >/dev/null 2>&1 || RCLONE="$HOME/.local/bin/rclone"
mkdir -p "$(dirname "$USAGE_LOCAL")"

usage_tick() {  # add INTERVAL seconds to this month's local counter
  python3 - "$USAGE_LOCAL" "$INTERVAL" <<'PY'
import json, sys, time, os
path, interval = sys.argv[1], float(sys.argv[2])
month = time.strftime('%Y-%m')
doc = {'month': month, 'gpu_s': 0.0, 'flushed_s': 0.0}
try:
    old = json.load(open(path))
    if old.get('month') == month:
        doc.update({k: float(old.get(k) or 0) for k in ('gpu_s', 'flushed_s')})
except Exception:
    pass
doc['gpu_s'] += interval
json.dump(doc, open(path, 'w'))
PY
}

usage_flush() {  # push cumulative month figure to Drive (overwrite ok)
  python3 - "$USAGE_LOCAL" "$HOST" "$NEST" <<'PY' | "$RCLONE" rcat "$USAGE_REMOTE_DIR/serve-${HOST}-$(date +%Y%m).json" >/dev/null 2>&1 || true
import json, sys, time
path, host, nest = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    doc = json.load(open(path))
except Exception:
    sys.exit(0)
doc.update({'host': host, 'ts': int(time.time()),
            'source': 'colab-serve-heartbeat',
            'note': 'sidecar-alive seconds ~ accelerator-connected serve time'})
print(json.dumps(doc, sort_keys=True))
PY
}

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
    if [ "$miss" -gt "$MISS_MAX" ]; then usage_flush; exit 0; fi
    rec="$(python3 -c 'import json,sys; print(json.dumps({"kind":"serve-worker","host":sys.argv[1],"ts":int(sys.argv[2]),"alive":False,"source":"colab-serve-heartbeat"}))' "$HOST" "$ts")"
  fi
  printf '%s\n' "$rec" | "$RCLONE" rcat "$REC" >/dev/null 2>&1 || true
  usage_tick
  # flush when accumulated-unflushed >= FLUSH_S
  due=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(int(d.get("gpu_s",0)-d.get("flushed_s",0) >= float(sys.argv[2])))' "$USAGE_LOCAL" "$FLUSH_S" 2>/dev/null || echo 0)
  if [ "$due" = "1" ]; then
    usage_flush
    python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["flushed_s"]=d.get("gpu_s",0); json.dump(d,open(p,"w"))' "$USAGE_LOCAL" 2>/dev/null || true
  fi
  sleep "$INTERVAL"
done
