#!/usr/bin/env bash
# cast-tv.sh — control the phone-screen -> Chromecast cast lane.
#
# Card: phone-screen-to-tv-hls-cast. Runbook: docs/kb/phone-screen-cast.md.
#
# What it does:
#   start   arm the on-device pipeline (~/cast-hls.on flag -> svc.sh spawns
#           cast-hls.sh + hls-serve.py), wait for a live HLS playlist, wake
#           the TV plug if needed, then media_player.play_media on
#           media_player.tony_tv_cast with the phone's LAN HLS URL.
#           VERIFY-AFTER-ACT: polls the player state — a 200 from
#           play_media is not proof the TV is playing.
#   stop    remove the flag (pipeline exits within one segment, LAN port
#           closes) + media_player.media_stop on the TV.
#   status  phone reachability, flag/process/playlist state, player state.
#   url     print the current stream URL (from hls-serve /healthz).
#
# Usage:
#   cast-tv.sh start [--phone-only]   # --phone-only: arm+wait, skip HA/TV
#   cast-tv.sh stop
#   cast-tv.sh status
#   cast-tv.sh url
#
# Env overrides:
#   PHONE_SSH     full ssh command prefix (default: auto-pick key)
#   PHONE_HOST    ssh target               (default tony@100.92.65.6)
#   PHONE_PORT    ssh port                 (default 8022)
#   CASTDIR       on-device HLS dir        (default below)
#   CAST_PORT     hls-serve port           (default 8010)
#   HA_BASE       HA base URL              (default tony-ha on omen)
#   HASS_TOKEN    HA long-lived token      (else sourced from
#                 ~/.config/secrets/nodered-ha.env)
#   CAST_PLAYER   media_player entity      (default media_player.tony_tv_cast)
#   PLUG_ENTITY   TV power plug            (default switch.plug_tv)
#   CAST_SEG      capture segment seconds  (default 3 — display hint only)

set -euo pipefail

PHONE_HOST="${PHONE_HOST:-tony@100.92.65.6}"
PHONE_TAILNET="${PHONE_TAILNET:-100.92.65.6}"
PHONE_PORT="${PHONE_PORT:-8022}"
CASTDIR="${CASTDIR:-/sdcard/Android/data/com.termux/files/cast-hls}"
CAST_PORT="${CAST_PORT:-8010}"
HA_BASE="${HA_BASE:-https://tony-omen.taila0626a.ts.net:8123}"
CAST_PLAYER="${CAST_PLAYER:-media_player.tony_tv_cast}"
PLUG_ENTITY="${PLUG_ENTITY:-switch.plug_tv}"
CAST_SEG="${CAST_SEG:-3}"

# --- ssh prefix: explicit override, else first existing key -------------
if [ -z "${PHONE_SSH:-}" ]; then
    for key in "$HOME/.ssh/id_ed25519_phone_dell" \
               "$HOME/.ssh/id_ed25519_phone"; do
        [ -f "$key" ] && PHONE_SSH="ssh -i $key" && break
    done
    [ -n "${PHONE_SSH:-}" ] || { echo "cast-tv: no phone ssh key found (~/.ssh/id_ed25519_phone*)" >&2; exit 1; }
fi
PHONE_SSH="$PHONE_SSH -p $PHONE_PORT -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new $PHONE_HOST"

# --- HA auth -------------------------------------------------------------
if [ -z "${HASS_TOKEN:-}" ] && [ -f "$HOME/.config/secrets/nodered-ha.env" ]; then
    set -a; . "$HOME/.config/secrets/nodered-ha.env"; set +a
fi
: "${HASS_TOKEN:?HASS_TOKEN not set (env or ~/.config/secrets/nodered-ha.env)}"

ha_get() { # entity_id -> state attribute value
    curl -sf -m 8 -H "Authorization: Bearer $HASS_TOKEN" \
        "$HA_BASE/api/states/$1" 2>/dev/null \
        | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin); print(d.get("state",""))
except Exception: print("")' || true
}

ha_attr() { # entity_id attr -> attribute value
    curl -sf -m 8 -H "Authorization: Bearer $HASS_TOKEN" \
        "$HA_BASE/api/states/$1" 2>/dev/null \
        | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin); print(d.get("attributes",{}).get(sys.argv[1],""))
except Exception: print("")' "$2" || true
}

ha_call() { # domain/service json -> http_code
    curl -s -m 15 -o /dev/null -w "%{http_code}" -X POST \
        -H "Authorization: Bearer $HASS_TOKEN" \
        -H "Content-Type: application/json" \
        -d "$2" "$HA_BASE/api/services/$1" || echo 000
}

phone() { # run a command on the phone; rc propagates
    $PHONE_SSH "$@"
}

phone_ok() {
    phone 'echo ok' >/dev/null 2>&1
}

stream_url() {
    # hls-serve binds the tailnet IP too — /healthz reports the LAN IP the
    # Chromecast must use (it cannot route to the tailnet). Fallback: ask
    # the phone's loopback bind directly over ssh (covers tailnet-down).
    local hz ip
    hz=$(curl -sf -m 8 "http://$PHONE_TAILNET:$CAST_PORT/healthz" 2>/dev/null || true)
    ip=$(printf '%s' "$hz" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("lan_ip") or "")
except Exception: print("")' 2>/dev/null || true)
    if [ -z "$ip" ] && phone_ok; then
        ip=$(phone "curl -sf -m 5 http://127.0.0.1:$CAST_PORT/healthz" 2>/dev/null \
             | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("lan_ip") or "")
except Exception: print("")' 2>/dev/null || true)
    fi
    [ -n "$ip" ] && printf 'http://%s:%s/hls/live.m3u8' "$ip" "$CAST_PORT"
}

wait_playlist() { # seconds
    local budget="${1:-90}"
    phone "for i in \$(seq 1 $budget); do
        [ -f '$CASTDIR/live.m3u8' ] && grep -q EXTINF '$CASTDIR/live.m3u8' && exit 0
        sleep 1
    done; exit 1" >/dev/null 2>&1
}

cmd_start() {
    local phone_only=0
    [ "${1:-}" = "--phone-only" ] && phone_only=1

    echo "== cast-tv start (phone-only=$phone_only)"
    if ! phone_ok; then
        echo "phone unreachable over ssh :$PHONE_PORT — Termux likely frozen" >&2
        echo "(CachedFreezerManager: unlock the phone once; watchdog may also recover it)" >&2
        exit 1
    fi

    if phone 'test -f ~/cast-hls.on' 2>/dev/null; then
        echo "pipeline already armed (cast-hls.on present)"
    else
        # arm + clear any stale playlist so the Chromecast never sees a
        # dead session's m3u8 (cast-hls.sh also resets at startup).
        phone "touch ~/cast-hls.on && rm -f '$CASTDIR/live.m3u8' '$CASTDIR'/seg_*.ts" \
            || { echo "failed to arm pipeline" >&2; exit 1; }
        echo "armed ~/cast-hls.on — waiting for first HLS segments (svc tick <=10s + ~$((CAST_SEG + 2))s capture)..."
    fi

    if ! wait_playlist 90; then
        echo "live.m3u8 did not appear within 90s — check on-device:" >&2
        echo "  ssh $PHONE_HOST -p $PHONE_PORT 'tail -20 ~/.svc-state/cast-hls.log'" >&2
        echo "  (common: Shizuku not running -> rish fails; pkg install rish needed)" >&2
        exit 1
    fi

    local url; url=$(stream_url)
    if [ -z "$url" ]; then
        echo "hls-serve /healthz did not report a LAN IP — is the phone on wifi?" >&2
        phone 'curl -s -m 5 http://127.0.0.1:'"$CAST_PORT"'/healthz' >&2 || true
        exit 1
    fi
    echo "stream: $url"

    if [ "$phone_only" = 1 ]; then
        echo "phone-only mode — TV untouched. Play manually or re-run without --phone-only."
        return 0
    fi

    # --- TV wake: plug first (Chromecast entity goes unavailable when the
    # TrueID box is powered off), then poll for the player to appear.
    local plug state i
    plug=$(ha_get "$PLUG_ENTITY")
    echo "plug $PLUG_ENTITY = ${plug:-?}"
    if [ "$plug" = "off" ]; then
        echo "switch.turn_on $PLUG_ENTITY -> $(ha_call switch/turn_on "{\"entity_id\":\"$PLUG_ENTITY\"}")"
    elif [ "$plug" = "unavailable" ]; then
        echo "WARN: plug entity unavailable — is tony-ha reachable at $HA_BASE?" >&2
    fi

    state=$(ha_get "$CAST_PLAYER")
    for i in $(seq 1 60); do
        [ "$state" != "unavailable" ] && [ -n "$state" ] && break
        sleep 2; state=$(ha_get "$CAST_PLAYER")
    done
    echo "player $CAST_PLAYER = ${state:-unreachable} (after ~$((i*2))s)"
    if [ "$state" = "unavailable" ] || [ -z "$state" ]; then
        echo "TV/Chromecast still unavailable — plug on but box not up yet?" >&2
        exit 1
    fi
    if [ "$state" = "off" ]; then
        echo "media_player.turn_on -> $(ha_call media_player/turn_on "{\"entity_id\":\"$CAST_PLAYER\"}")"
        sleep 5; state=$(ha_get "$CAST_PLAYER")
    fi

    # --- play_media: HLS mime first, plain 'video' fallback (yt-live pattern)
    local code
    code=$(ha_call media_player/play_media \
        "{\"entity_id\":\"$CAST_PLAYER\",\"media_content_id\":\"$url\",\"media_content_type\":\"application/vnd.apple.mpegurl\"}")
    if [ "$code" != "200" ]; then
        echo "play_media (hls mime) HTTP $code — retrying media_content_type=video"
        code=$(ha_call media_player/play_media \
            "{\"entity_id\":\"$CAST_PLAYER\",\"media_content_id\":\"$url\",\"media_content_type\":\"video\"}")
    fi
    echo "play_media HTTP $code — verifying..."
    [ "$code" = "200" ] || { echo "play_media failed" >&2; exit 1; }

    # verify-after-act: player must actually reach playing/buffering with
    # our content — a bare 200 proves nothing on a sleeping Chromecast.
    local ok=0 mcnt
    for i in $(seq 1 30); do
        state=$(ha_get "$CAST_PLAYER")
        case "$state" in
            playing|buffering|paused) ok=1; break ;;
        esac
        sleep 1
    done
    mcnt=$(ha_attr "$CAST_PLAYER" media_content_id)
    echo "player state=${state:-?} media_content_id=${mcnt:-?}"
    if [ "$ok" = 1 ]; then
        echo "CAST LIVE: $url"
    else
        echo "WARN: play_media accepted but player never reached playing " \
             "(state=${state:-?}) — check TV/receiver manually" >&2
        exit 1
    fi
}

cmd_stop() {
    echo "== cast-tv stop"
    if phone_ok; then
        phone 'rm -f ~/cast-hls.on' && echo "flag removed — pipeline exits within ~1 segment, :$CAST_PORT closes"
        phone 'sleep 8; pgrep -af "cast-hls|hls-serve" || echo "pipeline processes gone"' || true
    else
        echo "WARN: phone unreachable — flag NOT removed; pipeline may still be casting" >&2
    fi
    echo "media_stop $CAST_PLAYER -> $(ha_call media_player/media_stop "{\"entity_id\":\"$CAST_PLAYER\"}")"
}

cmd_status() {
    echo "== cast-tv status"
    if phone_ok; then
        echo "phone: ssh ok"
        phone "test -f ~/cast-hls.on && echo 'flag: armed' || echo 'flag: absent';
              pgrep -af 'cast-hls[.]sh|hls-serve[.]py' || echo 'pipeline procs: none';
              ls -la '$CASTDIR/' 2>/dev/null | tail -6" || true
    else
        echo "phone: UNREACHABLE (frozen/off-tailnet?)"
    fi
    local url; url=$(stream_url)
    echo "stream url: ${url:-<(hls-serve not answering)>}"
    echo "player $CAST_PLAYER: $(ha_get "$CAST_PLAYER")  plug $PLUG_ENTITY: $(ha_get "$PLUG_ENTITY")"
}

case "${1:-}" in
    start)  shift; cmd_start "$@" ;;
    stop)   cmd_stop ;;
    status) cmd_status ;;
    url)    u=$(stream_url); [ -n "$u" ] && echo "$u" || { echo "no stream" >&2; exit 1; } ;;
    *) echo "usage: $0 {start [--phone-only]|stop|status|url}" >&2; exit 2 ;;
esac
