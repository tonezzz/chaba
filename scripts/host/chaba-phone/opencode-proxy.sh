#!/data/data/com.termux/files/usr/bin/sh
# opencode-proxy.sh — chaba-phone loopback :4096 -> idc02 opencode-serve
# Card: opencode-phone-termux-proxy-durable (OPS-2935).
#
# Chain: phone socat 127.0.0.1:4096 -> ssh con01 -> ssh idc02 -> nc 100.123.163.11:4096
# Security invariant: phone authenticates ONLY to con01 using its existing
# Termux key; con01 authenticates to idc02 using con01's key. Never place
# a persistent phone SSH key on idc02 without explicit Tony approval.
#
# Supervised as a leaf by svc.sh (~/.chaba-services.conf); svc.sh checks
# http://127.0.0.1:4096/global/health every 60s and restarts after 3 non-200s.

HOME="${HOME:-/data/data/com.termux/files/home}"
LOG="$HOME/opencode-proxy.log"
if [ -f "$LOG" ] && [ "$(wc -c <"$LOG" 2>/dev/null || echo 0)" -gt 262144 ]; then
  mv -f "$LOG" "$LOG.1" 2>/dev/null
fi

pkill -f 'socat.*40[9]6' 2>/dev/null || true
nohup socat TCP-LISTEN:4096,bind=127.0.0.1,fork,reuseaddr \
  EXEC:"ssh -q -oBatchMode=yes -oConnectTimeout=8 -oServerAliveInterval=15 -oServerAliveCountMax=2 tony@100.72.146.39 ssh -q -oBatchMode=yes -oConnectTimeout=8 -oServerAliveInterval=15 -oServerAliveCountMax=2 tony@100.123.163.11 nc 100.123.163.11 4096" \
  >>"$LOG" 2>&1 &
echo opencode-proxy-started
