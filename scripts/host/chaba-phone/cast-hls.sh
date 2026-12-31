#!/data/data/com.termux/files/usr/bin/bash
# cast-hls.sh — phone screen -> HLS live playlist for the Chromecast lane.
#
# Card: phone-screen-to-tv-hls-cast. Canonical copy in the chaba repo at
# scripts/host/chaba-phone/cast-hls.sh — deployed to ~/cast-hls.sh on the
# phone; DO NOT edit on-device (edit repo copy, redeploy via
# ansible/playbooks/phone-node.yml -e phone_action=deploy-stack).
#
# Lifecycle: supervised by svc.sh via ~/.chaba-services.conf entry
# `cast-hls` — its require-path gate is ~/cast-hls.on, so the leaf only
# runs while the flag file exists. scripts/phone/cast-tv.sh (host) and
# the phoneapp /api/cast_* endpoints create/remove that flag. This script
# also polls the flag each cycle and exits when it disappears, so `stop`
# takes effect within one capture segment.
#
# Pipeline (per ~CAST_SEG seconds):
#   rish -c '/system/bin/screenrecord --time-limit N --size WxH
#          --bit-rate B <file>'   # shell-uid capture — the Termux uid gets
#                                # 'ERROR: no display' / screencap fails
#   ffmpeg -i <seg.mp4> -c copy -f hls ...  # remux to live.m3u8 + .ts
#
# Why segmented mp4->HLS instead of a raw h264 pipe: screenrecord v1.3 on
# MagicOS 9 has NO --output-format flag — mp4 container only, moov-at-end,
# not live-readable (verified on-device 2026-12-30, card comms). The
# per-segment remux gives ~SEG+2s glass-to-glass plus player buffer.
#
# Requirements on device (one-time, manual — see docs/kb/phone-screen-cast.md):
#   * Shizuku APK installed AND running (start via wireless debugging;
#     survives reboot, starter app re-arms)
#   * `pkg install rish` in Termux -> shell-uid command exec
#   * ffmpeg + python3 (already installed)
#
# KNOWN LIMITS (v1):
#   * Honor CachedFreezerManager freezes the whole Termux UID when the
#     screen is off + keyguard locked -> capture dies. Keep the phone
#     awake/unlocked during a cast.
#   * Video only — screenrecord has no audio path.
#   * If Shizuku dies mid-cast, rish calls fail; the script backs off and
#     retries (self-heals when Shizuku is restarted).
#
# Env knobs (all optional):
#   CAST_SEG      capture segment seconds        (default 3)
#   CAST_SIZE     screenrecord --size            (default 1280x720)
#   CAST_BITRATE  screenrecord --bit-rate        (default 4000000)
#   CAST_LIST     HLS playlist window (segments) (default 8)
#   CAST_HLS_DIR  work dir                       (default below)
#   CAST_SR       screenrecord path              (default /system/bin/screenrecord;
#                                               env override is for off-device testing only)

set -u

export PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
export HOME="${HOME:-/data/data/com.termux/files/home}"
export PATH="$PREFIX/bin:$PATH"

FLAG="$HOME/cast-hls.on"
CASTDIR="${CAST_HLS_DIR:-/sdcard/Android/data/com.termux/files/cast-hls}"
SEG="${CAST_SEG:-3}"
SIZE="${CAST_SIZE:-1280x720}"
BITRATE="${CAST_BITRATE:-4000000}"
LIST="${CAST_LIST:-8}"
SR="${CAST_SR:-/system/bin/screenrecord}"
RISHLOG="$HOME/.svc-state/cast-hls.rish.log"
# Wrap rish in `timeout` when available — a hung Shizuku binder call must
# not stall the flag-check loop (stop would never take effect).
if command -v timeout >/dev/null 2>&1; then
    RISH="timeout 45 rish"
else
    RISH="rish"
fi

log() { echo "$(date '+%Y-%m-%dT%H:%M:%S%z') cast-hls[$$] $*"; }

mkdir -p "$HOME/.svc-state" 2>/dev/null   # rish stderr capture target

# Best-effort wakelock so doze doesn't stall the pipeline mid-cast.
# NOTE: does NOT defeat CachedFreezerManager (Honor app-freeze) — see header.
if command -v termux-wake-lock >/dev/null 2>&1; then
    termux-wake-lock 2>/dev/null || true
    trap 'command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock 2>/dev/null; true' EXIT
fi

# ---------- dependency probes (re-runnable — idle loop re-checks) --------
deps_ok() {
    local b ruid
    for b in rish ffmpeg; do
        command -v "$b" >/dev/null 2>&1 || { log "missing binary: $b"; return 1; }
    done
    [ -x "$SR" ] || { log "missing $SR"; return 1; }

    # rish must yield shell uid (2000), not the Termux app uid — i.e.
    # Shizuku is installed AND currently running.
    ruid=$($RISH -c 'id -u' 2>/dev/null | tr -dc '0-9')
    [ "$ruid" = "2000" ] || {
        log "rish probe failed (uid='${ruid:-none}', want 2000) — is Shizuku running?"
        return 1
    }

    mkdir -p "$CASTDIR" 2>/dev/null
    touch "$CASTDIR/.wtest" 2>/dev/null && rm -f "$CASTDIR/.wtest" \
        || { log "CASTDIR not writable by Termux uid: $CASTDIR"; return 1; }
    # shell uid (screenrecord) must be able to write segments there too.
    $RISH -c "touch '$CASTDIR/.wtest' && rm -f '$CASTDIR/.wtest'" 2>/dev/null \
        || { log "CASTDIR not writable by shell uid (rish): $CASTDIR"; return 1; }
    return 0
}

if ! deps_ok; then
    # Idle until the flag disappears or deps appear — re-probe every 60s
    # so `pkg install rish` / a Shizuku start self-heals without a restart.
    while [ -f "$FLAG" ]; do
        sleep 60
        if deps_ok; then
            log "deps now OK — entering capture loop"
            break
        fi
    done
    [ -f "$FLAG" ] || { log "flag removed while deps missing — exiting"; exit 0; }
fi

# Fresh-session reset: drop a stale playlist only when it PREDATES this
# cast (live.m3u8 mtime < flag mtime). A svc.sh respawn mid-cast keeps
# the playlist — ffmpeg append_list continues numbering seamlessly, so
# the Chromecast never sees a gap. Stale playlists reference .ts files
# the janitor already reaped -> Chromecast would 404 mid-playlist.
if [ -f "$CASTDIR/live.m3u8" ] && python3 -c '
import os, sys
sys.exit(0 if os.path.getmtime(sys.argv[1]) < os.path.getmtime(sys.argv[2]) else 1)
' "$CASTDIR/live.m3u8" "$FLAG" 2>/dev/null; then
    log "stale live.m3u8 predates this cast — resetting session files"
    rm -f "$CASTDIR/live.m3u8" "$CASTDIR"/seg_*.ts "$CASTDIR"/seg_*.mp4 2>/dev/null
fi

log "start: seg=${SEG}s size=$SIZE br=$BITRATE list=$LIST dir=$CASTDIR"

# ---------- capture -> remux loop ---------------------------------------
i=0
fails=0
while [ -f "$FLAG" ]; do
    i=$((i + 1))
    seg="$CASTDIR/seg_$i.mp4"

    # capture (blocks ~SEG seconds; screenrecord self-exits at time-limit)
    # rish stderr -> bounded side log (256K cap; svc-state logs don't rotate)
    [ -f "$RISHLOG" ] && [ "$(wc -c <"$RISHLOG" 2>/dev/null || echo 0)" -gt 262144 ] \
        && : >"$RISHLOG"
    if ! $RISH -c "$SR --time-limit $SEG --size $SIZE --bit-rate $BITRATE '$seg'" 2>>"$RISHLOG"; then
        fails=$((fails + 1))
        rm -f "$seg"
        if [ $((fails % 5)) -eq 1 ]; then
            log "capture fail #$fails (rish/screenrecord rc!=0) — screen off/locked or Shizuku dead?"
        fi
        sleep 5   # backoff — do not hot-loop a frozen display
        continue
    fi

    if [ ! -s "$seg" ]; then
        fails=$((fails + 1))
        rm -f "$seg"
        log "empty segment (display off?) — retrying"
        sleep 5
        continue
    fi
    fails=0

    # remux mp4 -> HLS. append_list keeps prior entries; omit_endlist keeps
    # the playlist LIVE (no #EXT-X-ENDLIST — verified ffmpeg 8.x behavior);
    # independent_segments + discontinuity per input are automatic.
    # NOTE: ffmpeg's delete_segments does NOT reap files dropped from the
    # window across separate invocations (verified 2026-12-31) — the
    # python janitor below owns cleanup.
    if ! ffmpeg -hide_banner -loglevel warning -y \
            -i "$seg" -c copy -f hls \
            -hls_time "$SEG" -hls_list_size "$LIST" \
            -hls_flags delete_segments+append_list+omit_endlist+independent_segments \
            -hls_segment_filename "$CASTDIR/seg_%05d.ts" \
            "$CASTDIR/live.m3u8"; then
        log "ffmpeg remux failed for seg_$i.mp4 — skipping"
    fi
    rm -f "$seg"

    # janitor: drop seg files older than 10min (window is ~LIST*SEG
    # seconds, so anything that old is unreferenced) + orphan mp4s.
    # python3 (guaranteed on-device) instead of find -mmin: toybox find's
    # -mmin support is uncertain and a silent janitor failure fills /sdcard.
    python3 -c '
import os, sys, time
d, now = sys.argv[1], time.time()
for f in os.listdir(d):
    if f.startswith("seg_") and (f.endswith(".ts") or f.endswith(".mp4")):
        p = os.path.join(d, f)
        try:
            if now - os.path.getmtime(p) > 600:
                os.remove(p)
        except OSError:
            pass
' "$CASTDIR" 2>/dev/null

    # ~1 log line per 20 segments keeps svc-state log readable.
    if [ $((i % 20)) -eq 0 ]; then
        log "alive: $i segments captured, $(ls "$CASTDIR"/seg_*.ts 2>/dev/null | wc -l) ts buffered"
    fi
done

log "flag removed — exiting after $i segments"
exit 0
