#!/usr/bin/env bash
# send-viz.sh — push a viz assignment to every /apps/viz/ display running
# with ?dir=/api/input-bridge/viz-now. Card OPS-2690; nd:// + actions for
# live-music-viz-apps-viz (OPS-3335).
#
# The assignment lands on the input-bridge relay (idc03) and persists in
# viz-now.json next to the display registry; displays poll every 4s.
#
# Usage:
#   send-viz.sh '<raw json>'                          e.g. '{"preset":"kk-favorites","theme":"wave"}'
#   send-viz.sh src=<file> [theme=<t>] [viz=0|1] [tracks=a,b,c]
#   send-viz.sh nd=<ref>         # nd://song|album|playlist|search|latest|preset/<arg>
#   send-viz.sh preset=<name>    # samples|latest|kk-favorites|night-drive|golden-hour|pressure|slow-light|strange|world-echoes
#   send-viz.sh action=<play|pause|stop|next|prev|toggle>
#   send-viz.sh navidrome.song=<id> / navidrome.playlist=<name> / navidrome.search=<q>
#
# nd:// refs and preset/action are resolved by the viz page itself via
# Navidrome (screens need one-time auth — scripts/viz/pair-screens.sh
# bootstraps it). If the relay runs an old bridge that rejects the clean
# fields, the script retries with nd://cmd/src encoding automatically.
#
# Env: VIZ_API overrides the endpoint (default tony-dell edge -> idc03 relay).
set -euo pipefail

API="${VIZ_API:-https://tony-dell.taila0626a.ts.net/api/input-bridge/viz}"

if [ "${1:-}" = "" ]; then
  echo "usage: send-viz.sh '<json>' | src=<f> [theme=<t>] [viz=0|1] [playing=0|1] [tracks=a,b] [nd=<ref>] [preset=<n>] [action=<a>] [navidrome.<k>=<v>]" >&2
  exit 1
fi

post() { curl -s -o /tmp/viz-resp.json -w '%{http_code}' -X POST "$API" \
  -H 'content-type: application/json' -d "$1"; }

if [[ "$1" == \{* ]]; then
  CODE=$(post "$1")
  if [ "$CODE" != "200" ]; then cat /tmp/viz-resp.json >&2; echo >&2; exit 1; fi
  cat /tmp/viz-resp.json; echo
  exit 0
fi

BODY=$(python3 - "$@" <<'PY'
import json, sys
d = {}
nd = {}
ndref = None
for a in sys.argv[1:]:
    k, _, v = a.partition("=")
    if not k or not v:
        continue
    if k.startswith("navidrome."):
        nd[k.split(".", 1)[1]] = v
    elif k == "nd":
        ndref = v
    elif k == "tracks":
        d[k] = [t for t in v.split(",") if t]
    elif k == "viz":
        d[k] = v.lower() in ("1", "true", "on", "yes")
    elif k == "playing":
        d[k] = v.lower() in ("1", "true", "on", "yes")
    else:
        d[k] = v
if nd:
    d["navidrome"] = nd
elif ndref:
    d["navidrome"] = ndref if ndref.startswith("nd://") else "nd://" + ndref
print(json.dumps(d))
PY
)

# compat fallbacks for older bridges:
#  1. old bridges only accept src/tracks — fold nd/preset/action into nd://
#     refs appended to tracks (page resolves each entry; nd://cmd/* are
#     commands). Never clobbers an explicit src.
#  2. old bridges also require media on EVERY POST — modifier-only bodies
#     (theme/viz/action) borrow src/tracks from the current viz-now.
NOW="${API%/viz}/viz-now"
CODE=$(post "$BODY")
if [ "$CODE" != "200" ]; then
  FALLBACK=$(python3 - "$BODY" "$NOW" <<'PY'
import json, sys, urllib.request
d = json.loads(sys.argv[1])
nd = d.pop("navidrome", None)
preset = d.pop("preset", None)
action = d.pop("action", None)
refs = []
if nd is not None:
    if isinstance(nd, str):
        refs.append(nd if nd.startswith("nd://") else "nd://" + nd)
    else:
        k, v = next(iter(nd.items()))
        refs.append("nd://latest" if k == "latest" else f"nd://{k}/{v}")
if preset is not None:
    refs.append(f"nd://preset/{preset}")
if action is not None:
    refs.append(f"nd://cmd/{action}")
existing = []
if d.get("src"):
    existing.append(d.pop("src"))
existing += d.get("tracks") or []
if not existing and not refs:
    # modifier-only body — borrow the live assignment's media
    try:
        cur = json.load(urllib.request.urlopen(sys.argv[2], timeout=8))
        if cur.get("src"): existing.append(cur["src"])
        existing += cur.get("tracks") or []
    except Exception:
        pass
if refs or existing:
    d["tracks"] = list(dict.fromkeys(existing + refs))[:50]
    d.pop("src", None)
print(json.dumps(d))
PY
)
  CODE=$(post "$FALLBACK")
  if [ "$CODE" != "200" ]; then
    cat /tmp/viz-resp.json >&2; echo >&2
    echo "send-viz: bridge rejected clean and fallback forms" >&2
    exit 1
  fi
  echo "(fell back to nd:///merged encoding — deploy stacks/web/input-bridge to idc03 for clean fields)" >&2
fi
cat /tmp/viz-resp.json; echo
