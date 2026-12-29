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
VIZ_SCREENS="${VIZ_SCREENS:-tony-macbook tony-omen}"
NAVIDROME_ENV="${NAVIDROME_ENV:-$HOME/.config/secrets/navidrome.env}"
PROFILE_DIR=".config/viz-chrome"
CDP_PORT=9222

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
  for h in $hosts; do
    echo "== $h =="
    # NB: pgrep -f can't be used here — the ssh remote cmdline itself
    # contains the profile path, so it self-matches. CDP :9222 is the
    # liveness signal that matters anyway.
    remote "$h" "
      if curl -sf -m 3 http://127.0.0.1:$CDP_PORT/json/version >/dev/null 2>&1; then
        echo 'viz-chrome already running (cdp up)'
      else
        DISPLAY=:20 XAUTHORITY=\$HOME/.Xauthority nohup google-chrome \
          --user-data-dir=\$HOME/$PROFILE_DIR \
          --remote-debugging-port=$CDP_PORT --remote-debugging-address=127.0.0.1 \
          --start-fullscreen --autoplay-policy=no-user-gesture-required \
          --disable-session-crashed-bubble --no-first-run --no-default-browser-check \
          --disable-features=Translate \
          '$URL' >/tmp/viz-chrome.log 2>&1 &
        ok=''
        for i in 1 2 3 4 5 6 7 8 9 10; do
          sleep 1
          curl -sf -m 2 http://127.0.0.1:$CDP_PORT/json/version >/dev/null 2>&1 \
            && { ok=1; break; }
        done
        [ -n \"\$ok\" ] && echo 'launched (cdp up)' \
          || { echo 'LAUNCH FAILED — /tmp/viz-chrome.log:'; tail -5 /tmp/viz-chrome.log; }
      fi
      curl -s -m 4 http://127.0.0.1:$CDP_PORT/json 2>/dev/null | python3 -c '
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
  for h in $hosts; do
    echo "== $h =="
    # 922[2] bracket: the ssh cmdline carries the pattern text, not "9222",
    # so pkill can't kill its own shell. Port-scoped = only viz-chrome.
    remote "$h" "pkill -f 'remote-debugging-port=922[2]' && echo stopped || echo 'not running'"
  done
  ;;
status)
  for h in $hosts; do
    echo "== $h =="
    remote "$h" "
      pgrep -af 'viz-chrom[e]' | grep -v pgrep | head -2 || echo '  not running'
      curl -s -m 4 http://127.0.0.1:$CDP_PORT/json 2>/dev/null | python3 -c '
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
  echo "usage: pair-screens.sh [launch|status|stop] [host ...]" >&2; exit 1;;
esac
