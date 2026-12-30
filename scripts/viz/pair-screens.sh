#!/usr/bin/env bash
# pair-screens.sh — open fullscreen /apps/viz/ on the living-room PC
# displays so they follow the same input-bridge director assignment
# (?dir=/api/input-bridge/viz-now polls every 4s = the sync channel).
# Card live-music-viz-apps-viz (OPS-3335).
#
# Targets (both run an always-on XFCE session on DISPLAY :20):
#   tony-macbook — Xorg :20 (chrome-remote-desktop virtual display)
#   tony-omen    — Xvfb :20 1920x1080
# Each gets a dedicated chrome profile (~/.config/viz-chrome) so the viz
# tab never collides with interactive chrome instances, plus
# --remote-debugging-port=9222 (localhost only) for verification.
#
# Target syntax: <host>[:physical[:cdp_port]]
#   <host>            — the remote/CRD session on DISPLAY :20 (default)
#   <host>:physical   — the seat0 console session instead (Wayland
#                       Xwayland for X11 apps). On tony-macbook this is
#                       the real Retina panel + dock monitors; the CRD
#                       desktop stays clean for remote work. Requires a
#                       logged-in seat0 session (GDM autologin or manual
#                       login). CDP port defaults to 9223 so it can run
#                       alongside a :20 viz-chrome.
#
# Default screens are PHYSICAL-ONLY (2026-12-30, Tony): the viz display
# belongs on the real panel; remote desktops are for work. Pass hosts
# explicitly to override, e.g. `pair-screens.sh launch tony-macbook`.
#
# Navidrome auth bootstrap: the launch URL carries a one-time
# #auth=<user>:<salt>:<token> fragment (computed from
# ~/.config/secrets/navidrome.env on this host) — the page stores it in
# the profile's localStorage and strips the fragment, so the token never
# reaches server access logs. Re-run after a navidrome password rotation.
#
# Usage:
#   pair-screens.sh            # launch/reuse on all screens
#   pair-screens.sh status     # report which screens have viz-chrome up
#   pair-screens.sh <host> ... # subset, e.g. pair-screens.sh tony-omen
#
# Env: VIZ_URL (full page URL), VIZ_SCREENS (space-separated hosts),
#      NAVIDROME_ENV (default ~/.config/secrets/navidrome.env).
set -euo pipefail

VIZ_URL="${VIZ_URL:-https://tony-dell.taila0626a.ts.net/apps/viz/?dir=/api/input-bridge/viz-now&auto=1&theme=wave}"
VIZ_SCREENS="${VIZ_SCREENS:-tony-macbook:physical}"
NAVIDROME_ENV="${NAVIDROME_ENV:-$HOME/.config/secrets/navidrome.env}"
PROFILE_DIR=".config/viz-chrome"
CDP_PORT=9222

# Resolve a target spec "host[:physical[:port]]" into shell vars.
parse_target() {
  T_HOST="${1%%:*}"
  T_PHYSICAL=0; T_CDP=$CDP_PORT
  case "$1" in
    *:physical*)
      T_PHYSICAL=1
      T_CDP="${1##*:physical:}"
      [ "$T_CDP" = "$1" ] && T_CDP=9223
      ;;
  esac
}

# Remote command prefix that lands inside the seat0 console session:
# finds the user's Xwayland display + mutter Xauthority + session bus.
PHYSICAL_ENV='rt=/run/user/$(id -u); xa=$(ls $rt/.mutter-Xwaylandauth.* 2>/dev/null | head -1); xw=$(pgrep -u $(id -u) -f "Xwayland :" | head -1); disp=$(tr "\\0" " " < /proc/$xw/cmdline 2>/dev/null | grep -o ":[0-9]*" | head -1); [ -n "$xa" ] && [ -n "$disp" ] || { echo "NO_SEAT0_SESSION (need a logged-in console session)"; exit 3; }; export XDG_RUNTIME_DIR=$rt DISPLAY=$disp XAUTHORITY=$xa DBUS_SESSION_BUS_ADDRESS=unix:path=$rt/bus WAYLAND_DISPLAY=wayland-0'

cmd="launch"
case "${1:-}" in
  launch|status|stop) cmd="$1"; shift ;;
esac
hosts="${*:-$VIZ_SCREENS}"

# --- auth fragment (optional; page falls back to unlock overlay) ---------
frag=""
if [ -f "$NAVIDROME_ENV" ]; then
  set -a; . "$NAVIDROME_ENV"; set +a
  salt="viz$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  if [ -n "${NAVIDROME_PASSWORD:-}" ]; then
    tok=$(printf '%s%s' "$NAVIDROME_PASSWORD" "$salt" | md5sum | cut -d' ' -f1)
    frag="#auth=${NAVIDROME_USER:-kk}:${salt}:${tok}"
  fi
fi
URL="${VIZ_URL}${frag}"

remote() { ssh -o BatchMode=yes -o ConnectTimeout=8 "$1" "$2"; }

case "$cmd" in
launch)
  for spec in $hosts; do
    parse_target "$spec"; h=$T_HOST; cdp=$T_CDP
    echo "== $spec =="
    # NB: pgrep -f can't be used here — the ssh remote cmdline itself
    # contains the profile path, so it self-matches. CDP :$cdp is the
    # liveness signal that matters anyway.
    if [ "$T_PHYSICAL" = 1 ]; then senv="$PHYSICAL_ENV; "; else senv="DISPLAY=:20 XAUTHORITY=\$HOME/.Xauthority "; fi
    remote "$h" "
      $senv
      if curl -sf -m 3 http://127.0.0.1:$cdp/json/version >/dev/null 2>&1; then
        echo 'viz-chrome already running (cdp up)'
      else
        nohup google-chrome \
          --user-data-dir=\$HOME/$PROFILE_DIR \
          --remote-debugging-port=$cdp --remote-debugging-address=127.0.0.1 \
          --start-fullscreen --autoplay-policy=no-user-gesture-required \
          --disable-session-crashed-bubble --no-first-run --no-default-browser-check \
          --disable-features=Translate \
          '$URL' >/tmp/viz-chrome${T_PHYSICAL:+-phys}.log 2>&1 &
        ok=''
        for i in 1 2 3 4 5 6 7 8 9 10; do
          sleep 1
          curl -sf -m 2 http://127.0.0.1:$cdp/json/version >/dev/null 2>&1 \
            && { ok=1; break; }
        done
        [ -n \"\$ok\" ] && echo 'launched (cdp up)' \
          || { echo 'LAUNCH FAILED — /tmp/viz-chrome${T_PHYSICAL:+-phys}.log:'; tail -5 /tmp/viz-chrome${T_PHYSICAL:+-phys}.log; }
      fi
      curl -s -m 4 http://127.0.0.1:$cdp/json 2>/dev/null | python3 -c '
import sys, json
try:
    ts = json.load(sys.stdin)
    viz = [t for t in ts if \"apps/viz\" in t.get(\"url\", \"\")]
    for t in viz: print(\"  tab:\", t.get(\"title\", \"?\")[:60], \"|\", t.get(\"url\", \"\")[:90])
    if not viz: print(\"  (no apps/viz tab in CDP list yet)\")
except Exception as e: print(\"  cdp:\", e)
' || true
    "
  done
  ;;
stop)
  for spec in $hosts; do
    parse_target "$spec"; h=$T_HOST; cdp=$T_CDP
    echo "== $spec =="
    # 922[2] bracket: the ssh cmdline carries the pattern text, not "9222",
    # so pkill can't kill its own shell. Port-scoped = only viz-chrome.
    # port-scoped pkill: "922[2]"/"922[3]" matches the literal port but
    # not the pattern text in our own ssh cmdline.
    pport="${cdp:0:3}[${cdp: -1}]"
    remote "$h" "pkill -f 'remote-debugging-port=$pport' && echo stopped || echo 'not running'"
  done
  ;;
status)
  for spec in $hosts; do
    parse_target "$spec"; h=$T_HOST; cdp=$T_CDP
    echo "== $spec =="
    remote "$h" "
      pgrep -af 'viz-chrom[e]' | grep -v pgrep | head -2 || echo '  not running'
      curl -s -m 4 http://127.0.0.1:$cdp/json 2>/dev/null | python3 -c '
import sys, json
try:
    ts = json.load(sys.stdin)
    viz = [t for t in ts if \"apps/viz\" in t.get(\"url\", \"\")]
    print(\"  viz tabs:\", len(viz))
    for t in viz[:3]: print(\"   \", t.get(\"title\", \"?\")[:60])
except Exception: print(\"  cdp: unreachable\")
' || true
    " || echo "  ssh failed"
  done
  ;;
*)
  echo "usage: pair-screens.sh [launch|status|stop] [host[:physical[:port]] ...]" >&2; exit 1;;
esac
