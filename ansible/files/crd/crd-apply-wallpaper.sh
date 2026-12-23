#!/bin/bash
# crd-apply-wallpaper — make the CRD virtual XFCE session visually
# distinct per host (card-less fix of 2026-12-23: omen/macbook CRD
# sessions were indistinguishable — same fleet-default XFCE, and
# xfdesktop is degenerate in fresh CRD sessions so every desktop was
# plain black).
#
# Two mechanisms, because xfdesktop in CRD virtual sessions is flaky:
#   1. xfconf xfdesktop backdrop -> per-host wallpaper PNG, plus an
#      xfdesktop restart (the CRD-spawned xfdesktop is frequently a
#      degenerate 10x10 offscreen window that draws nothing at all;
#      a restart gets it drawing — verified on tony-omen 2026-12-23).
#   2. everything is user-level (~/.local) — no root needed.
#
# Runs in the background from ~/.chrome-remote-desktop-session at
# session start, and once via --once from the playbook for the
# already-running session.
set -u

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

apply() {
  command -v xfconf-query >/dev/null || return 1
  [ -f "$WALLPAPER" ] || return 1
  out=$(xrandr --query 2>/dev/null | awk '/ connected/{print $1; exit}')
  [ -z "$out" ] && return 1

  xfconf-query -c xfdesktop -l 2>/dev/null | grep '/last-image$' | while read -r prop; do
    xfconf-query -c xfdesktop -p "$prop" -s "$WALLPAPER" 2>/dev/null
  done

  for mon in "$out" 0; do
    base="/backdrop/screen0/monitor${mon}/workspace0"
    xfconf-query -c xfdesktop -p "$base/last-image" --create -t string -s "$WALLPAPER" 2>/dev/null
    xfconf-query -c xfdesktop -p "$base/image-style" --create -t int -s 3 2>/dev/null
  done

  # the CRD-spawned xfdesktop is often degenerate (10x10 offscreen,
  # draws nothing — verified omen/macbook 2026-12-23); a restart makes
  # it pick up the wallpaper. Only restart when it looks broken.
  geo=$(xwininfo -root -children 2>/dev/null | awk '/"xfdesktop"/{print $0; exit}')
  case "$geo" in
    *10x10*+-100*|*" 10x10+"*)
      pkill -u "$USER" -x xfdesktop 2>/dev/null
      sleep 1
      (xfdesktop --disable-wm-check >/dev/null 2>&1 &)
      sleep 3
      ;;
  esac
  xfdesktop --reload >/dev/null 2>&1
  return 0
}

for i in $(seq 1 24); do
  if apply; then
    sleep 3
    apply
    exit 0
  fi
  [ "$ONCE" = 1 ] && exit 1
  sleep 5
done
exit 1
