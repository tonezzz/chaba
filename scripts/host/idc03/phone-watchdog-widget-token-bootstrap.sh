#!/usr/bin/env bash
# phone-watchdog-widget-token-bootstrap.sh — provision the secret material used
# by phone-watchdog v3.9 on idc03/chaba-phone. The Termux:Widget execution
# token is a device-local UUID generated lazily by the widget app. This script
# never prints the token. It writes:
#   1. ~/.config/secrets/phone-watchdog-widget.env (chmod 600 backup)
#   2. /data/local/tmp/chaba-termux-widget-thaw on the phone (chmod 600)
# The phone helper is transferred with adb push, not shell interpolation, so
# the token is not exposed in adbd command lines/logcat. Run on idc03.
# Re-run after reinstalling/clearing Termux:Widget or wiping /data/local/tmp.
set -euo pipefail

PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
ADB=$HOME/platform-tools/adb
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
STATE=$HOME/.local/state
OUT=$HOME/.config/secrets/phone-watchdog-widget.env
HELPER=/data/local/tmp/chaba-termux-widget-thaw
WIDGET_DATA="com.termux.file:/data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw"
WIDGET_COMP="com.termux.widget/.TermuxLaunchShortcutActivity"
FORCE=0

for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    --out=*) OUT=${arg#--out=} ;;
    *) echo "usage: $0 [--force] [--out=PATH]" >&2; exit 2 ;;
  esac
done

valid_uuid(){
  printf '%s' "${1:-}" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
}

EP=$(cat "$STATE/phone-watchdog.adb-endpoint" 2>/dev/null || true)
[ -n "$EP" ] || EP="$PHONE_TS:5555"
timeout 8 "$ADB" connect "$EP" >/dev/null 2>&1 || true
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null || true)" = device ] || {
  echo "adb endpoint unavailable: $EP" >&2
  exit 1
}

ssh_phone(){
  timeout 15 ssh $SSHOPT "tony@$PHONE_TS" "$@" 2>/dev/null || \
  timeout 15 ssh $SSHOPT "tony@$PHONE_LAN" "$@" 2>/dev/null
}

# Provision the canonical no-op background task. Termux:Widget executes files
# under .shortcuts/tasks with the APP_SHELL runner; the mere service/process
# start inside the com.termux uid is the thaw. Keep this deterministic so a
# cleared/reinstalled phone can be reprovisioned from this host script alone.
ssh_phone 'mkdir -p /data/data/com.termux/files/home/.shortcuts/tasks; printf "%s\n" "#!/data/data/com.termux/files/usr/bin/sh" "exit 0" > /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw; chmod 700 /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw; test -x /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw' || {
  echo "could not provision watchdog-thaw shortcut on phone" >&2
  exit 1
}

token=""
if [ "$FORCE" != 1 ] && [ -s "$OUT" ]; then
  existing=$(sed -n 's/^PHONE_WATCHDOG_WIDGET_TOKEN=//p' "$OUT" 2>/dev/null | head -1 | tr -d '\r')
  if valid_uuid "$existing"; then
    token=$existing
  fi
fi

prefs_tmp=""
outtmp=""
helper_tmp=""
cleanup(){
  [ -z "$prefs_tmp" ] || { shred -u "$prefs_tmp" 2>/dev/null || rm -f "$prefs_tmp"; }
  [ -z "$outtmp" ] || { shred -u "$outtmp" 2>/dev/null || rm -f "$outtmp"; }
  [ -z "$helper_tmp" ] || { shred -u "$helper_tmp" 2>/dev/null || rm -f "$helper_tmp"; }
}
trap cleanup EXIT

if [ -z "$token" ]; then
  # A dummy-token launch is enough to make Termux:Widget lazily generate its
  # token. It does not execute the shortcut because the token does not match.
  timeout 12 "$ADB" -s "$EP" shell \
    "am start -f 0x10000000 -n $WIDGET_COMP -a com.termux.service_execute -d '$WIDGET_DATA' --es com.termux.shortcut.token DUMMYTOKEN" \
    >/dev/null 2>&1 || true
  sleep 4

  prefs_tmp=$(mktemp "$STATE/phone-widget-prefs.XXXXXX")
  chmod 600 "$prefs_tmp"
  ssh_phone 'cat /data/data/com.termux.widget/shared_prefs/com.termux.widget_preferences.xml' > "$prefs_tmp" || {
    echo "could not read widget preferences through Termux ssh" >&2
    exit 1
  }

  token=$(grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' "$prefs_tmp" | head -1 || true)
fi

valid_uuid "$token" || {
  echo "no valid widget token found/provisioned" >&2
  exit 1
}

mkdir -p "$(dirname "$OUT")"
chmod 700 "$(dirname "$OUT")" 2>/dev/null || true
outtmp=$(mktemp "$OUT.XXXXXX")
chmod 600 "$outtmp"
printf 'PHONE_WATCHDOG_WIDGET_TOKEN=%s\n' "$token" > "$outtmp"
mv -f "$outtmp" "$OUT"
chmod 600 "$OUT"
outtmp=""

helper_tmp=$(mktemp "$STATE/phone-widget-helper.XXXXXX")
chmod 600 "$helper_tmp"
cat > "$helper_tmp" <<EOF
#!/system/bin/sh
am start -f 0x10000000 -n $WIDGET_COMP -a com.termux.service_execute -d '$WIDGET_DATA' --es com.termux.shortcut.token '$token' >/dev/null 2>&1
EOF

timeout 15 "$ADB" -s "$EP" push "$helper_tmp" "$HELPER" >/dev/null
timeout 8 "$ADB" -s "$EP" shell "chmod 600 $HELPER" >/dev/null 2>&1 || true
local_size=$(stat -c%s "$helper_tmp")
remote_size=$(timeout 8 "$ADB" -s "$EP" shell "wc -c < $HELPER" 2>/dev/null | tr -d '[:space:]' || true)
[ "$remote_size" = "$local_size" ] || {
  echo "phone helper size mismatch after push" >&2
  exit 1
}

echo "token env written: $OUT (mode=600); phone helper pushed: $HELPER (bytes=$local_size, mode=600)"
