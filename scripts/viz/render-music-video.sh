#!/usr/bin/env bash
# render-music-video.sh — render an audio track into a music-visualization
# MP4 (showwaves + showspectrum overlay) for /apps/viz/ mix-mode playback.
# Card OPS-2690. Runs on any host with ffmpeg (tony-omen verified ~1.7x
# realtime at 1080p30 on CPU).
#
# Usage:
#   render-music-video.sh <input.(mp3|wav|flac)> [output.mp4] [duration_s]
#
# Output defaults to ./<input-basename>-viz.mp4. Add -movflags +faststart
# is built in (progressive playback). Publish with publish-viz-media.sh.
set -euo pipefail

IN="${1:?usage: render-music-video.sh <input audio> [output.mp4] [duration_s]}"
OUT="${2:-${IN%.*}-viz.mp4}"
DUR="${3:-}"
[ -f "$IN" ] || { echo "input not found: $IN" >&2; exit 1; }

ARGS=( -y -v error -i "$IN"
  -filter_complex "[0:a]asplit=2[wa][sp];\
[wa]showwaves=s=1920x1080:mode=cline:colors=0x00e5ff|0xff3df0,format=yuv420p[v1];\
[sp]showspectrum=s=1920x1080:slide=1:color=intensity,format=yuv420p[v2];\
[v2][v1]overlay=format=auto[v]"
  -map "[v]" -map 0:a
  -c:v libx264 -preset veryfast -crf 23 -c:a aac -b:a 192k
  -movflags +faststart )
[ -n "$DUR" ] && ARGS+=( -t "$DUR" )
ARGS+=( "$OUT" )

echo "rendering $IN -> $OUT ${DUR:+(first ${DUR}s)}"
time ffmpeg "${ARGS[@]}"
ls -lh "$OUT"
