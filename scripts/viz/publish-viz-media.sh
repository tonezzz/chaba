#!/usr/bin/env bash
# publish-viz-media.sh — drop a media file onto the tony-dell web origin so
# /apps/viz/ can play it. Card OPS-2690.
#
# Two destinations:
#   samples (small, meant to be committed)  -> repo apps/viz/samples/ (git flow)
#   renders (large MP4s, NOT committed)     -> tony-dell host media cache
#       /home/tony/.cache/yt-live-media/viz/  ->  /apps/yt-cache/viz/<name>
#     (existing web.container mount; same-origin for the viz page so
#      WebAudio analyser stays untainted)
#
# Usage:
#   publish-viz-media.sh <file> [name]        # -> yt-cache/viz/<name>
#   publish-viz-media.sh --now <file.json>    # -> yt-cache/viz/now.json (file-based director;
#                                             #    canonical send is scripts/viz/send-viz.sh -> POST /api/input-bridge/viz)
set -euo pipefail

DELL="${VIZ_DELL:-tony-dell}"
DEST_DIR=".cache/yt-live-media/viz"
BASE_URL="https://tony-dell.taila0626a.ts.net/apps/yt-cache/viz"

if [ "${1:-}" = "--now" ]; then
  F="${2:?usage: publish-viz-media.sh --now <now.json>}"
  NAME="now.json"
else
  F="${1:?usage: publish-viz-media.sh <file> [name] | --now <now.json>}"
  NAME="${2:-$(basename "$F")}"
fi
[ -f "$F" ] || { echo "file not found: $F" >&2; exit 1; }

ssh -o BatchMode=yes "$DELL" "mkdir -p ~/$DEST_DIR"
scp -q "$F" "$DELL:$DEST_DIR/$NAME"
echo "published: $BASE_URL/$NAME"
