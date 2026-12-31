#!/bin/sh
# ada-nest-heartbeat — standard phone-home for Ada Nest member devices.
#
# POSTs one upsert doc to MDDB (collection "ada-nest-heartbeats",
# key "heartbeat/<hostname>") every run. Designed for cron or a
# LaunchDaemon/systemd timer at ~5min cadence.
#
# Goes over the tailnet by default — so a successful beat proves BOTH
# "I'm online" and "my tailnet path works" (reachable while traveling).
# Silence while the host is LAN-alive => tailnet broken or host off-net.
#
# Env:  MDDB_URL   (default http://100.102.134.91:11026/v1 — idc03 tailnet)
#       NEST_ROLE  (e.g. apple-silicon-workstation)
#       OLLAMA_VERSION_URL  optional ollama /api/version probe override
#       HEARTBEAT_EXTRA_CMD  optional command adding a "extra" JSON field
#
# Install (macOS): deploy alongside net.adanest.heartbeat.plist.

set -u
# launchd/su contexts give a minimal PATH; set one that covers sbin + brew.
export PATH=/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
MDDB_URL="${MDDB_URL:-http://100.102.134.91:11026/v1}"
HOST="$(hostname -s 2>/dev/null || hostname)"
# Some Mac network setups resolve the hostname to the LAN address. Prefer
# macOS's stable LocalHostName so the heartbeat key does not become "192".
case "$HOST" in
  ""|*[!0-9.]*) ;;
  *) HOST="$(scutil --get LocalHostName 2>/dev/null || true)" ;;
esac
[ -n "$HOST" ] || HOST="$(hostname 2>/dev/null || echo member-device)"
ROLE="${NEST_ROLE:-member-device}"

tailnet_ip() {
  for bin in /usr/local/bin/tailscale /opt/homebrew/bin/tailscale tailscale; do
    [ -x "$bin" ] || command -v "$bin" >/dev/null 2>&1 || continue
    "$bin" ip -4 2>/dev/null | head -1 && return
  done
  echo ""
}

lan_ip() {
  ifconfig 2>/dev/null | awk '/inet / && $2 != "127.0.0.1" && $2 !~ /^169\.254/ {print $2; exit}'
}

svc_ollama() {
  url="${OLLAMA_VERSION_URL:-http://127.0.0.1:11434/api/version}"
  curl -s -m 3 -o /dev/null -w "%{http_code}" "$url" 2>/dev/null | grep -q 200 \
    && echo true || echo false
}

tmux_jobs() {
  for bin in /opt/homebrew/bin/tmux /usr/bin/tmux tmux; do
    command -v "$bin" >/dev/null 2>&1 || continue
    "$bin" ls 2>/dev/null | cut -d: -f1 | paste -sd, - ; return
  done
  echo ""
}

disk_free_gb() {
  if [ "$(uname -s)" = "Darwin" ]; then
    df -g / 2>/dev/null | awk 'NR==2 {print $4}'
  else
    df -B1G / 2>/dev/null | awk 'NR==2 {gsub(/G/,"",$4); print $4}'
  fi
}

uptime_s() {
  if [ "$(uname -s)" = "Darwin" ]; then
    sysctl -n kern.boottime 2>/dev/null |
      sed 's/.*{ sec = //;s/,.*//' |
      awk -v n=$(date +%s) '{print n-$1}'
  else
    cut -d' ' -f1 /proc/uptime 2>/dev/null | cut -d. -f1
  fi
}

load_1m() {
  if [ "$(uname -s)" = "Darwin" ]; then
    sysctl -n vm.loadavg 2>/dev/null |
      awk '{gsub(/[{}]/, ""); print $1}'
  else
    cut -d' ' -f1 /proc/loadavg 2>/dev/null
  fi
}

# Admission gates normalize load_1m by core count; emit an integer or 0
# (unknown) so an absent/bogus value cannot break the JSON payload.
cpu_cores() {
  n=""
  if [ "$(uname -s)" = "Darwin" ]; then
    n=$(sysctl -n hw.ncpu 2>/dev/null)
  else
    n=$(getconf _NPROCESSORS_ONLN 2>/dev/null || nproc 2>/dev/null)
  fi
  case "$n" in
    ''|*[!0-9]*) echo 0 ;;
    *) echo "$n" ;;
  esac
}

# smctemp occasionally emits 0.0 with a "could not get valid sensor value"
# hint — retry briefly and reject implausible readings instead of posting
# null on a transient SMC miss.
smctemp_read() {
  flag=${2:--c}
  n=0
  while [ "$n" -lt 3 ]; do
    v=$("$1" "$flag" 2>/dev/null | head -1)
    case "$v" in
      ''|*[!0-9.]*) ;;
      *) awk -v v="$v" 'BEGIN{exit !(v>0 && v<150)}' && { echo "$v"; return 0; } ;;
    esac
    n=$((n+1))
    [ "$n" -lt 3 ] && sleep 0.4
  done
  return 1
}

cpu_temp_c() {
  # Apple Silicon: smctemp (user-built, no root). launchd gives a minimal
  # PATH that omits ~/.local/bin — check the absolute path independently
  # of `command -v` so a beat under launchd still carries a number.
  if command -v smctemp >/dev/null 2>&1; then
    smctemp_read smctemp && return
  fi
  if [ -x "$HOME/.local/bin/smctemp" ]; then
    smctemp_read "$HOME/.local/bin/smctemp" && return
  fi
  if [ "$(uname -s)" = "Linux" ]; then
    for z in /sys/class/thermal/thermal_zone*/temp; do
      [ -r "$z" ] || continue
      t=$(cat "$z" 2>/dev/null) || continue
      [ "${t:-0}" -gt 1000 ] && awk -v t="$t" 'BEGIN{printf "%.1f", t/1000}' && return
    done
  fi
  echo "null"
}

gpu_temp_c() {
  # Under ollama/Metal the GPU runs hotter than the CPU — carry both so the
  # admission gate can use max(cpu_temp_c, gpu_temp_c) without a second
  # read on the receiving side. On Linux without smctemp this is null.
  if command -v smctemp >/dev/null 2>&1; then
    smctemp_read smctemp -g && return
  fi
  if [ -x "$HOME/.local/bin/smctemp" ]; then
    smctemp_read "$HOME/.local/bin/smctemp" -g && return
  fi
  echo "null"
}

EXTRA=""
[ -n "${HEARTBEAT_EXTRA_CMD:-}" ] && EXTRA="\"extra\": $(sh -c "$HEARTBEAT_EXTRA_CMD" 2>/dev/null || echo null),"

PAYLOAD=$(cat <<EOF
{"collection":"ada-nest-heartbeats","key":"heartbeat/$HOST","lang":"en",
"contentMd":"{\"host\":\"$HOST\",\"role\":\"$ROLE\",\"ts\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"tailnet_ip\":\"$(tailnet_ip)\",\"lan_ip\":\"$(lan_ip)\",\"ollama_ok\":$(svc_ollama),\"tmux_jobs\":\"$(tmux_jobs)\",\"disk_free_gb\":$(disk_free_gb),\"load_1m\":$(load_1m),\"cpu_cores\":$(cpu_cores),\"cpu_temp_c\":$(cpu_temp_c),\"gpu_temp_c\":$(gpu_temp_c),\"uptime_s\":$(uptime_s || echo 0),$EXTRA\"platform\":\"$(uname -s)\"}",
"meta":{"host":["$HOST"],"kind":["nest-heartbeat"],"ts":["$(date -u +%Y-%m-%dT%H:%M:%SZ)"]}}
EOF
)

curl -s -m 15 -o /dev/null -w "%{http_code}" -X POST "$MDDB_URL/add" \
  -H "content-type: application/json" -d "$PAYLOAD" | grep -q 200 \
  && echo "beat ok $HOST -> $MDDB_URL" || echo "beat FAILED $HOST -> $MDDB_URL"
