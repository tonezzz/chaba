#!/usr/bin/env bash
# rika-hmi-watch — substitute RK600 watchdog while mn01 (tailnet subnet
# router) is down. Runs on idc03, reaches the device through michael-ha's
# live leg on 192.168.31.0/24.
#
# Per tick: ping gw -> ping HMI -> ping ESP32. When the HMI is up, telnet in
# and verify `default via 192.168.31.1` + an ESTABLISHED upload socket to
# :8899. Missing route is re-added immediately; a dead upload socket counts
# misses and restarts com.android.Samkoonhmi after 2 (mirrors the omen
# watchdog). Transitions + remediations log to watch.log; HMI recovery and
# any remediation post a comment on the site-outage card.
set -u
GW=192.168.31.1
HMI=192.168.31.148
ESP32=192.168.31.231
SSH="ssh -o ConnectTimeout=8 -o BatchMode=yes root@michael-ha"
DIR="$HOME/.local/state/rika-hmi-watch"
STATE="$DIR/state"
LOG="$DIR/watch.log"
CARD="logs-auto-mn01-unreachable"
API="http://127.0.0.1:8787/comment"
APP_RESTART_AFTER_MISSES=2
mkdir -p "$DIR"

ts() { date -u +%FT%TZ; }
say() { echo "$(ts) $*" >> "$LOG"; }
comment() {
  curl -sm15 -X POST "$API" -H "Content-Type: application/json" \
    -d "{\"id\":\"$CARD\",\"from\":\"chaba\",\"text\":$(python3 -c "import json,sys;print(json.dumps(sys.argv[1]))" "$1")}" \
    >> "$LOG" 2>&1
}
ping_site() { $SSH "ping -c2 -W3 $1 >/dev/null 2>&1"; }

# telnet <cmds...> — pipe commands to the HMI shell, return transcript
hmi_telnet() {
  { local i; for c in "$@"; do printf "%s\r\n" "$c"; sleep 1.5; done; } \
    | $SSH "nc -w 12 $HMI 23" 2>/dev/null
}

getf() { grep -oE "$1=[a-z_0-9]+" "$STATE" 2>/dev/null | cut -d= -f2; }
prev_hmi=$(getf hmi); prev_hmi=${prev_hmi:-unknown}
prev_esp=$(getf esp); prev_esp=${prev_esp:-unknown}
misses=$(getf miss); misses=${misses:-0}

if ! ping_site "$GW"; then
  hmi=site_path_dead; esp=site_path_dead
else
  ping_site "$HMI"   && hmi=up   || hmi=down
  ping_site "$ESP32" && esp=up   || esp=down
fi

# --- remediation: only when the HMI answers ping --------------------------
fix=""
if [ "$hmi" = up ]; then
  out=$(hmi_telnet "ip route" "netstat -tn | grep 8899")
  if ! echo "$out" | grep -q "default via $GW"; then
    say "default route missing — re-adding"
    hmi_telnet "route add default gw $GW dev wlan0" \
               "setprop net.dns1 $GW" "setprop net.dns2 8.8.8.8" >/dev/null
    fix="route re-added"
    misses=0
  fi
  if ! echo "$out" | grep -qE "8899\s+.*ESTABLISHED"; then
    misses=$((misses+1))
    if [ "$misses" -ge "$APP_RESTART_AFTER_MISSES" ]; then
      say "no ESTABLISHED :8899 after $misses misses — restarting Samkoonhmi"
      hmi_telnet "am force-stop com.android.Samkoonhmi" "sleep 3" \
        "am start -n com.android.Samkoonhmi/.activity.LoginActivity" >/dev/null
      fix="${fix:+$fix + }app restarted"
      misses=0
    else
      say "no ESTABLISHED :8899 (miss $misses)"
    fi
  else
    misses=0
  fi
fi

# --- transitions -----------------------------------------------------------
if [ "$hmi" != "$prev_hmi" ] || [ "$esp" != "$prev_esp" ]; then
  say "hmi: $prev_hmi->$hmi esp: $prev_esp->$esp"
  if [ "$hmi" = up ] && [ "$prev_hmi" != up ]; then
    comment "rika-hmi-watch: RK600 HMI ($HMI) back on the LAN. Watchdog will verify route + :8899 and remediate if needed."
  elif [ "$hmi" = down ] && [ "$prev_hmi" = up ]; then
    comment "rika-hmi-watch: RK600 HMI ($HMI) dropped off the LAN again."
  fi
fi
[ -n "$fix" ] && comment "rika-hmi-watch: auto-remediated HMI: $fix. Check cloud dataTime goes fresh within ~5 min."
printf "checked=%s hmi=%s esp=%s miss=%s\n" "$(ts)" "$hmi" "$esp" "$misses" > "$STATE"
