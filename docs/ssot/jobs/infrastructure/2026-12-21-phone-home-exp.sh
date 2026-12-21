#!/usr/bin/env bash
# phone-home-exp.sh — controlled KEYCODE_HOME-after-thaw experiment.
# Runs ON idc03. Replaces phone-watchdog protection for $DUR seconds with:
#   every ~5s gap: adb shell 'KEYCODE_WAKEUP; <exact NONFOCUS_THAW>; sleep 2; KEYCODE_HOME'
# Samples freeze/wakefulness/lock/focus every ~8s, ssh+phoneapp every ~25s.
# trap restores phone-watchdog.service + .timer on ANY exit.
set -u
DUR=${1:-180}
LOG=${2:-$HOME/.local/state/phone-home-exp.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=$(mktemp /tmp/phone-home-exp-abort.XXXXXX)
rm -f "$ABORT_F"

mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# EXACT copy of NONFOCUS_THAW from deployed phone-watchdog.sh v3.7.
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'
POKE="input keyevent KEYCODE_WAKEUP; $NONFOCUS_THAW; sleep 2; input keyevent KEYCODE_HOME"

restore(){
  systemctl --user start phone-watchdog.service >/dev/null 2>&1
  systemctl --user start phone-watchdog.timer >/dev/null 2>&1
  log "RESTORE phone-watchdog.service+timer start issued at $(ts)"
}
trap restore EXIT INT TERM

# --- endpoint (same order as watchdog: cached EPFILE -> ts:5555) ---
EP=$(cat "$EPFILE" 2>/dev/null)
[ -z "$EP" ] && EP="$PHONE_TS:5555"
timeout 8 "$ADB" connect "$EP" >/dev/null 2>&1
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null)" = "device" ] || EP="$PHONE_TS:5555"
log "EP=$EP dur=${DUR}s"

state_dump(){
  timeout 15 "$ADB" -s "$EP" shell '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power | grep -m1 "mWakefulness="
    dumpsys window | grep -m1 "mDreamingLockscreen="
    dumpsys window | grep -m1 "mFocusedApp="
    dumpsys activity activities | grep -m3 "ResumedActivity"
  ' 2>/dev/null | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

ssh_probe(){
  if timeout 12 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null; then echo ok
  elif timeout 12 ssh $SSHOPT tony@$PHONE_LAN true 2>/dev/null; then echo ok-lan
  else echo fail; fi
}

phoneapp_probe(){
  curl -s --max-time 6 -o /dev/null -w '%{http_code}' http://100.92.65.6:8000/status.json 2>/dev/null || echo curlfail
}

FREEZE_STREAK=0
SSH_FAIL_STREAK=0

sample_loop(){
  local fs=0 ul=0 out
  while [ ! -f "$ABORT_F" ]; do
    out=$(state_dump)
    echo "$(ts) SAMPLE $out" >> "$LOG"
    # abort if a human unlocked mid-window (Awake + keyguard dismissed),
    # requiring 2 consecutive samples to skip wake-transition blips
    case "$out" in
      *mWakefulness=Awake*mDreamingLockscreen=false*|*mDreamingLockscreen=false*mWakefulness=Awake*)
        ul=$((ul+1)) ;;
      *) ul=0 ;;
    esac
    if [ "$ul" -ge 2 ]; then
      echo "$(ts) ABORT phone Awake+unlocked mid-window (user active?)" >> "$LOG"
      touch "$ABORT_F"; exit 0
    fi
    if echo "$out" | grep -q "cgroup.freeze=1"; then fs=$((fs+1)); else fs=0; fi
    if [ "$fs" -ge 3 ]; then
      echo "$(ts) ABORT sustained cgroup.freeze=1 across $fs samples" >> "$LOG"
      touch "$ABORT_F"; exit 0
    fi
    sleep 6
  done
}

ssh_loop(){
  local ss=0 r p
  while [ ! -f "$ABORT_F" ]; do
    r=$(ssh_probe); p=$(phoneapp_probe)
    echo "$(ts) SSH $r phoneapp=$p" >> "$LOG"
    case "$r" in ok|ok-lan) ss=0 ;; *) ss=$((ss+1)) ;; esac
    if [ "$ss" -ge 3 ]; then
      echo "$(ts) ABORT sustained ssh failure across $ss probes" >> "$LOG"
      touch "$ABORT_F"; exit 0
    fi
    sleep 25
  done
}

# --- pre-flight: only run while positively locked or asleep ---
pre=$(state_dump)
log "PRE $pre"
case "$pre" in
  *mDreamingLockscreen=true*|*mWakefulness=Asleep*|*mWakefulness=Dozing*) ;;
  *) log "ABORT pre-flight: phone not confirmed locked/asleep - refusing to poke"; exit 1 ;;
esac

log "BASELINE_SAMPLE $(state_dump)"
log "STOP phone-watchdog.timer+service at $(ts)"
systemctl --user stop phone-watchdog.timer >/dev/null 2>&1
systemctl --user stop phone-watchdog.service >/dev/null 2>&1
sleep 1
log "post-stop is-active service=$(systemctl --user is-active phone-watchdog.service 2>/dev/null) timer=$(systemctl --user is-active phone-watchdog.timer 2>/dev/null)"

sample_loop & SAMP_PID=$!
ssh_loop & SSH_PID=$!

end=$(( $(date +%s) + DUR ))
i=0
while [ "$(date +%s)" -lt "$end" ] && [ ! -f "$ABORT_F" ]; do
  i=$((i+1))
  timeout 12 "$ADB" -s "$EP" shell "$POKE" >/dev/null 2>&1
  rc=$?
  echo "$(ts) POKE#$i rc=$rc" >> "$LOG"
  [ "$rc" != 0 ] && log "POKE#$i adb rc=$rc (transport issue)"
  sleep 5
done

aborted=0; [ -f "$ABORT_F" ] && aborted=1
log "POKE_LOOP_DONE iters=$i abort=$aborted at $(ts)"
kill $SAMP_PID $SSH_PID 2>/dev/null
wait $SAMP_PID $SSH_PID 2>/dev/null
rm -f "$ABORT_F"
log "FINAL $(state_dump)"
exit 0
