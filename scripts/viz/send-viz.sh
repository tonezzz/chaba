#!/usr/bin/env bash
# send-viz.sh — push a viz assignment to every /apps/viz/ display running
# with ?dir=/api/input-bridge/viz-now. Card OPS-2690.
#
# The assignment lands on the input-bridge relay (idc03) and persists in
# viz-now.json next to the display registry; displays poll every 4s.
#
# Usage:
#   send-viz.sh '<raw json>'                    e.g. '{"src":"/apps/yt-cache/viz/x.mp4","theme":"wave"}'
#   send-viz.sh src=<file> [theme=<t>] [viz=0|1] [tracks=a,b,c]
#
# Env: VIZ_API overrides the endpoint (default tony-dell edge -> idc03 relay).
set -euo pipefail

API="${VIZ_API:-https://tony-dell.taila0626a.ts.net/api/input-bridge/viz}"

if [ "${1:-}" = "" ]; then
  echo "usage: send-viz.sh '<json>' | src=<f> [theme=<t>] [viz=0|1] [tracks=a,b]" >&2
  exit 1
fi

if [[ "$1" == \{* ]]; then
  BODY="$1"
else
  BODY=$(python3 - "$@" <<'PY'
import json, sys
d = {}
for a in sys.argv[1:]:
    k, _, v = a.partition("=")
    if k == "tracks":
        d[k] = [t for t in v.split(",") if t]
    elif k == "viz":
        d[k] = v.lower() in ("1", "true", "on", "yes")
    elif k:
        d[k] = v
print(json.dumps(d))
PY
)
fi

curl -sf -X POST "$API" -H 'content-type: application/json' -d "$BODY"
echo
