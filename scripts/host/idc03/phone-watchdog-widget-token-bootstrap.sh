#!/usr/bin/env bash
# phone-watchdog-widget-token-bootstrap.sh — provision the device-local secret
# material used by phone-watchdog v3.9 on chaba-phone. The Termux:Widget
# execution token is a UUID generated lazily by the widget app. This script
# never prints the token and never writes a host-side backup. It installs:
#   1. /data/local/tmp/.config/secrets/phone-watchdog-widget.env (chmod 600)
#   2. /data/local/tmp/chaba-termux-widget-thaw (chmod 600, no inline token)
#   3. ~/.shortcuts/tasks/watchdog-thaw in Termux (an execution-stamp no-op)
# Secret files are transferred with adb push, not shell interpolation, so the
# token is not exposed in adbd command lines/logcat. Run on idc03. Re-run
# after reinstalling/clearing Termux:Widget or wiping /data/local/tmp.
set -euo pipefail

PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
ADB=$HOME/platform-tools/adb
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
STATE=$HOME/.local/state
SECRET_DIR=/data/local/tmp/.config/secrets
SECRET_FILE=$SECRET_DIR/phone-watchdog-widget.env
HELPER=/data/local/tmp/chaba-termux-widget-thaw
STAMP=/sdcard/Android/media/com.termux/watchdog-thaw.stamp
WIDGET_DATA="com.termux.file:/data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw"
WIDGET_COMP="com.termux.widget/.TermuxLaunchShortcutActivity"
TEST=0

for arg in "$@"; do
  case "$arg" in
    --test) TEST=1 ;;
    *) echo "usage: $0 [--test]" >&2; exit 2 ;;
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

ssh_copy_phone(){ # $1=local file $2=remote destination
  timeout 15 ssh $SSHOPT "tony@$PHONE_TS" "cat > $2" < "$1" 2>/dev/null || \
  timeout 15 ssh $SSHOPT "tony@$PHONE_LAN" "cat > $2" < "$1" 2>/dev/null
}

prefs_tmp=""
secret_tmp=""
helper_tmp=""
shortcut_tmp=""
cleanup(){
  [ -z "$prefs_tmp" ] || { shred -u "$prefs_tmp" 2>/dev/null || rm -f "$prefs_tmp"; }
  [ -z "$secret_tmp" ] || { shred -u "$secret_tmp" 2>/dev/null || rm -f "$secret_tmp"; }
  [ -z "$helper_tmp" ] || rm -f "$helper_tmp"
  [ -z "$shortcut_tmp" ] || rm -f "$shortcut_tmp"
}
trap cleanup EXIT

# Provision the canonical background task. Termux:Widget executes files under
# .shortcuts/tasks with the APP_SHELL runner; the mere service/process start
# inside the com.termux uid is the thaw. The unique execution stamp lets the
# shell helper distinguish real execution from a stale token or missing task.
# Honor/Android 15 live evidence: the app-specific external-files directory
# is not writable even to the Termux app uid on this build; Android/media is
# the verified shared stamp location writable by Termux and readable by shell.
shortcut_tmp=$(mktemp "$STATE/phone-widget-shortcut.XXXXXX")
cat > "$shortcut_tmp" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
STAMP=/sdcard/Android/media/com.termux/watchdog-thaw.stamp
mkdir -p /sdcard/Android/media/com.termux 2>/dev/null
printf '%s %s\n' "$(date +%s 2>/dev/null)" "$$" > "$STAMP" 2>/dev/null
exit 0
EOF
ssh_phone 'mkdir -p /data/data/com.termux/files/home/.shortcuts/tasks' || {
  echo "could not create shortcuts directory on phone" >&2
  exit 1
}
ssh_copy_phone "$shortcut_tmp" /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw || {
  echo "could not install watchdog-thaw shortcut on phone" >&2
  exit 1
}
ssh_phone 'chmod 700 /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw; test -x /data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw' || {
  echo "watchdog-thaw shortcut missing/not executable after install" >&2
  exit 1
}

# A dummy-token launch is enough to make Termux:Widget lazily generate its
# token. It does not execute the shortcut because the token does not match.
# Always re-read the phone's current preferences; a host-side cached token
# would become stale after widget data is cleared.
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
valid_uuid "$token" || {
  echo "no valid widget token found/provisioned" >&2
  exit 1
}

# Separate secret material from executable logic. The token lives only in the
# chmod-600 shell-local env file; the helper reads it at runtime and contains
# no inline credential.
secret_tmp=$(mktemp "$STATE/phone-widget-secret.XXXXXX")
chmod 600 "$secret_tmp"
printf 'PHONE_WATCHDOG_WIDGET_TOKEN=%s\n' "$token" > "$secret_tmp"

timeout 8 "$ADB" -s "$EP" shell "mkdir -p $SECRET_DIR; chmod 700 $SECRET_DIR" >/dev/null 2>&1 || true
timeout 15 "$ADB" -s "$EP" push "$secret_tmp" "$SECRET_FILE" >/dev/null
timeout 8 "$ADB" -s "$EP" shell "chmod 600 $SECRET_FILE" >/dev/null 2>&1 || true

helper_tmp=$(mktemp "$STATE/phone-widget-helper.XXXXXX")
cat > "$helper_tmp" <<'EOF'
#!/system/bin/sh
SECRET=/data/local/tmp/.config/secrets/phone-watchdog-widget.env
STAMP=/sdcard/Android/media/com.termux/watchdog-thaw.stamp
WIDGET_DATA='com.termux.file:/data/data/com.termux/files/home/.shortcuts/tasks/watchdog-thaw'
WIDGET_COMP='com.termux.widget/.TermuxLaunchShortcutActivity'
TOKEN=$(sed -n 's/^PHONE_WATCHDOG_WIDGET_TOKEN=//p' "$SECRET" 2>/dev/null | head -1 | tr -d '\r')
printf '%s' "$TOKEN" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' || exit 2
before=$(cat "$STAMP" 2>/dev/null)
am start -f 0x10000000 -n "$WIDGET_COMP" -a com.termux.service_execute -d "$WIDGET_DATA" --es com.termux.shortcut.token "$TOKEN" >/dev/null 2>&1 || exit 1
i=0
while [ "$i" -lt 10 ]; do
  now=$(cat "$STAMP" 2>/dev/null)
  [ -n "$now" ] && [ "$now" != "$before" ] && exit 0
  sleep 0.2
  i=$((i + 1))
done
exit 1
EOF

timeout 15 "$ADB" -s "$EP" push "$helper_tmp" "$HELPER" >/dev/null
timeout 8 "$ADB" -s "$EP" shell "chmod 600 $HELPER" >/dev/null 2>&1 || true
local_size=$(stat -c%s "$helper_tmp")
remote_size=$(timeout 8 "$ADB" -s "$EP" shell "wc -c < $HELPER" 2>/dev/null | tr -d '[:space:]' || true)
[ "$remote_size" = "$local_size" ] || {
  echo "phone helper size mismatch after push" >&2
  exit 1
}
secret_size=$(stat -c%s "$secret_tmp")
remote_secret_size=$(timeout 8 "$ADB" -s "$EP" shell "wc -c < $SECRET_FILE" 2>/dev/null | tr -d '[:space:]' || true)
[ "$remote_secret_size" = "$secret_size" ] || {
  echo "phone secret size mismatch after push" >&2
  exit 1
}

if [ "$TEST" = 1 ]; then
  timeout 8 "$ADB" -s "$EP" shell "sh $HELPER" >/dev/null 2>&1 || {
    echo "phone helper execution test failed" >&2
    exit 1
  }
fi

echo "phone secret/helper provisioned: $SECRET_FILE and $HELPER (modes=600, helper_bytes=$local_size)"
