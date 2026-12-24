#!/bin/bash
# crd-apply-wallpaper — make the CRD virtual XFCE session visually
# distinct per host (2026-12-23: omen/macbook CRD sessions were
# indistinguishable — same fleet-default XFCE, and xfdesktop in CRD
# sessions starts degenerate: a 10x10 offscreen window that draws
# nothing, leaving every desktop featureless black).
#
# Mechanism: point the xfconf xfdesktop backdrop at the per-host
# wallpaper PNG, then restart xfdesktop once — a fresh xfdesktop draws
# the wallpaper correctly (verified tony-omen 2026-12-23). All
# user-level (~/.local), no root.
#
# Runs in the background from ~/.chrome-remote-desktop-session at
# session start, and once via --once from the playbook for the
# already-running session.
set -u
USER="${USER:-$(id -un)}"  # ansible/non-login shells have no USER; set -u would abort

WALLPAPER="$HOME/.local/share/crd-wallpaper.png"
export DISPLAY="${DISPLAY:-:20}"
export XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}"
ONCE=0
[ "${1:-}" = "--once" ] && ONCE=1

# The session bus address is not in our environment when invoked from
# ssh/ansible; harvest it from a running xfce process.
if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
  for pid in $(pgrep -u "$USER" -f 'xfdesktop|xfconfd|xfce4-session' 2>/dev/null); do
    addr=$(tr '\0' '\n' < /proc/"$pid"/environ 2>/dev/null | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p' | head -1)
    if [ -n "$addr" ]; then
      export DBUS_SESSION_BUS_ADDRESS="$addr"
      break
    fi
  done
fi

# phase 1: wait until the X server answers and xfconf is usable
ready() {
  command -v xfconf-query >/dev/null || return 1
  [ -f "$WALLPAPER" ] || return 1
  xrandr --query 2>/dev/null | grep -q ' connected'
}
i=0
until ready; do
  i=$((i + 1))
  [ "$ONCE" = 1 ] && exit 1
  [ "$i" -ge 24 ] && exit 1
  sleep 5
done

# phase 2: set the backdrop on every monitor/workspace variant in use
out=$(xrandr --query 2>/dev/null | awk '/ connected/{print $1; exit}')
xfconf-query -c xfdesktop -l 2>/dev/null | grep '/last-image$' | while read -r prop; do
  xfconf-query -c xfdesktop -p "$prop" -s "$WALLPAPER" 2>/dev/null
done
for mon in "$out" 0; do
  base="/backdrop/screen0/monitor${mon}/workspace0"
  xfconf-query -c xfdesktop -p "$base/last-image" --create -t string -s "$WALLPAPER" 2>/dev/null
  xfconf-query -c xfdesktop -p "$base/image-style" --create -t int -s 3 2>/dev/null
done

# phase 2.5: disable xfwm4 GL compositing — the CRD virtual display
# renders via llvmpipe, which xfwm4 flags as an unsupported GL
# renderer: compositing produces visual artifacts (Tony's report,
# 2026-12-24) and can crash the session. Xvfb sessions do not need a
# compositor. xfconf key is use_compositing (NOT compositing).
xfconf-query -c xfwm4 -p /general/use_compositing --create -t bool -s false 2>/dev/null
xfconf-query -c xfwm4 -p /general/use_compositing -s false 2>/dev/null

# phase 3: restart xfdesktop once (the CRD-spawned one is degenerate);
# a fresh instance renders the backdrop. Harmless on healthy sessions —
# it just redraws.
if pgrep -u "$USER" -x xfdesktop >/dev/null 2>&1; then
  pkill -u "$USER" -x xfdesktop 2>/dev/null
  sleep 1
fi
(xfdesktop --disable-wm-check >/dev/null 2>&1 &)
sleep 3
xfdesktop --reload >/dev/null 2>&1

# the xfdesktop backdrop is best-effort (degenerate in CRD sessions) —
# the reliable per-host distinction is the click-through overlay chip.
OVERLAY="$HOME/.local/bin/crd-host-overlay.py"
if [ -f "$OVERLAY" ]; then
  for p in $(pgrep -u "$USER" -f "^python3 $OVERLAY" 2>/dev/null); do
    kill "$p" 2>/dev/null
  done
  setsid nohup python3 "$OVERLAY" >/dev/null 2>&1 < /dev/null &
fi
exit 0
