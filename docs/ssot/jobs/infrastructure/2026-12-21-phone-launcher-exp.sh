#!/usr/bin/env bash
# phone-launcher-exp.sh — controlled EXPLICIT-LAUNCHER-START experiment (OPS-2914).
# Runs ON idc03. Replaces phone-watchdog protection for the cycle window with:
#   per cycle: production poke -> sleep 2 -> ONE launcher start -> sample ~15s
# Cycle 1 uses the generic HOME intent; if it fails to reorder tasks, later
# cycles use the explicit resolved launcher component (0x10200000).
# trap restores phone-watchdog.service + .timer on ANY exit.
set -u
CYCLES=${1:-3}
LOG=${2:-$HOME/.local/state/phone-launcher-exp.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=$(mktemp /tmp/phone-launcher-exp-abort.XXXXXX)
rm -f "$ABORT_F"

mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# EXACT copy of NONFOCUS_THAW from deployed phone-watchdog.sh v3.7 (line 229).
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'
PROD_POKE="input keyevent KEYCODE_WAKEUP; $NONFOCUS_THAW"
# Launcher targets (resolved read-only 2026-12-21 ~13:20 +07):
#   pm resolve-activity -a MAIN -c HOME -> com.hihonor.android.launcher/.unihome.UniHomeLauncher (isDefault=true)
HOME_START='am start -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.HOME'
LAUNCHER_COMP='com.hihonor.android.launcher/com.hihonor.android.launcher.unihome.UniHomeLauncher'
EXPL_START="am start -f 0x10200000 -n $LAUNCHER_COMP"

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
log "EP=$EP cycles=$CYCLES dur=per-cycle"

state_dump(){
  timeout 15 "$ADB" -s "$EP" shell '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power | grep -m1 "mWakefulness="
    dumpsys window | grep -m1 "mDreamingLockscreen="
    dumpsys window | grep -m1 "mFocusedApp="
    dumpsys activity activities | grep -m3 "ResumedActivity"
  ' 2>/dev/null | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

is_termux_top(){ # rc 0 if mFocusedApp or topResumedActivity is com.termux
  local out; out=$(state_dump)
  case "$out" in
    *com.termux*|*com\.termux*) return 0 ;;
  esac
  return 1
}

ssh_probe(){
  if timeout 12 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null; then echo ok
  elif timeout 12 ssh $SSHOPT tony@$PHONE_LAN true 2>/dev/null; then echo ok-lan
  else echo fail; fi
}

phoneapp_probe(){
  curl -s --max-time 6 -o /dev/null -w '%{http_code}' http://100.92.65.6:8000/status.json 2>/dev/null || echo curlfail
}

# background safety loop: ssh/phoneapp every ~12s, abort on 2 consecutive ssh fails
ssh_loop(){
  local ss=0 r p
  while [ ! -f "$ABORT_F" ]; do
    r=$(ssh_probe); p=$(phoneapp_probe)
    echo "$(ts) SSH $r phoneapp=$p" >> "$LOG"
    case "$r" in ok|ok-lan) ss=0 ;; *) ss=$((ss+1)) ;; esac
    if [ "$ss" -ge 2 ]; then
      echo "$(ts) ABORT sustained ssh failure across $ss probes" >> "$LOG"
      touch "$ABORT_F"; return 0
    fi
    sleep 12
  done
}

# foreground sampler for one cycle's isolation window.
# args: label seconds — aborts on: Awake+unlocked (2 consecutive handled by
# caller via pre-check each sample), freeze=1 x3, or ABORT_F from ssh loop.
freeze_streak=0
sample_window(){
  local label=$1 secs=$2 i=0 out
  local end=$(( $(date +%s) + secs ))
  while [ "$(date +%s)" -lt "$end" ] && [ ! -f "$ABORT_F" ]; do
    i=$((i+1))
    out=$(state_dump)
    echo "$(ts) ${label}_SAMPLE#$i $out" >> "$LOG"
    case "$out" in
      *mWakefulness=Awake*mDreamingLockscreen=false*|*mDreamingLockscreen=false*mWakefulness=Awake*)
        echo "$(ts) ABORT ${label}: phone Awake+unlocked/keyguard-dismissed mid-window" >> "$LOG"
        touch "$ABORT_F"; return 1 ;;
    esac
    if echo "$out" | grep -q "cgroup.freeze=1"; then freeze_streak=$((freeze_streak+1)); else freeze_streak=0; fi
    if [ "$freeze_streak" -ge 3 ]; then
      echo "$(ts) ABORT ${label}: sustained cgroup.freeze=1 across $freeze_streak samples" >> "$LOG"
      touch "$ABORT_F"; return 1
    fi
    sleep 1
  done
  return 0
}

# --- pre-flight: only run while positively locked or asleep ---
pre=$(state_dump)
log "PRE $pre"
case "$pre" in
  *mDreamingLockscreen=true*|*mWakefulness=Asleep*|*mWakefulness=Dozing*) ;;
  *) log "ABORT pre-flight: phone not confirmed locked/asleep - refusing to poke"; exit 1 ;;
esac
r=$(ssh_probe); log "PRE_SSH $r phoneapp=$(phoneapp_probe)"
case "$r" in ok|ok-lan) ;; *) log "ABORT pre-flight: ssh already failing before control"; exit 1 ;; esac

log "BASELINE_SAMPLE $(state_dump)"
log "STOP phone-watchdog.timer+service at $(ts)"
systemctl --user stop phone-watchdog.timer >/dev/null 2>&1
systemctl --user stop phone-watchdog.service >/dev/null 2>&1
sleep 1
log "post-stop is-active service=$(systemctl --user is-active phone-watchdog.service 2>/dev/null) timer=$(systemctl --user is-active phone-watchdog.timer 2>/dev/null)"

ssh_loop & SSH_PID=$!

# --- ensure TermuxActivity residual frontmost (spec step 2) ---
if ! is_termux_top; then
  log "PRE_STATE Termux not top/focused - sending one production poke to recreate residual at $(ts)"
  timeout 12 "$ADB" -s "$EP" shell "$PROD_POKE" >/dev/null 2>&1
  sleep 4
  log "POST_POKE_STATE $(state_dump)"
fi

# --- isolated cycles ---
launch_mode=generic
success=0
for c in $(seq 1 "$CYCLES"); do
  [ -f "$ABORT_F" ] && break
  if [ "$launch_mode" = generic ]; then LAUNCH_CMD="$HOME_START"; else LAUNCH_CMD="$EXPL_START"; fi
  log "CYCLE#$c mode=$launch_mode start=$(ts)"
  # FileReceiver poke (production shape), then ~2s, then ONE launcher start
  timeout 12 "$ADB" -s "$EP" shell "$PROD_POKE" >/dev/null 2>&1
  log "CYCLE#$c POKE rc=$?"
  sleep 2
  lout=$(timeout 12 "$ADB" -s "$EP" shell "$LAUNCH_CMD" 2>&1)
  lrc=$?
  log "CYCLE#$c LAUNCH rc=$lrc out=$(echo "$lout" | tr '\n' '|')"
  # if generic am start itself failed, switch to explicit for next cycle
  if [ "$launch_mode" = generic ] && { [ "$lrc" != 0 ] || echo "$lout" | grep -qiE "error|exception|denied"; }; then
    launch_mode=explicit
    log "CYCLE#$c generic HOME intent failed at am level - switching to explicit component"
  fi
  # ~15s isolation: sample every ~1-2s, NO further pokes
  sample_window "C${c}" 16 || break
  # verdict for this cycle: did a non-Termux activity reach top/focused?
  now_out=$(state_dump)
  log "CYCLE#$c POST_WINDOW $now_out"
  termux_top=0
  echo "$now_out" | grep -qE "mFocusedApp=ActivityRecord\{[^}]*com\.termux|topResumedActivity=ActivityRecord\{[^}]*com\.termux" && termux_top=1
  if [ "$termux_top" = 0 ] && echo "$now_out" | grep -q "mDreamingLockscreen=true"; then
    log "CYCLE#$c RESULT: non-Termux top/focused with keyguard still engaged - SUCCESS candidate"
    success=1
    break
  fi
  # switch to explicit if generic didn't reorder and we haven't tried it
  if [ "$launch_mode" = generic ]; then launch_mode=explicit; fi
  sleep 3
done

aborted=0; [ -f "$ABORT_F" ] && aborted=1
log "LOOP_DONE cycles_done success=$success abort=$aborted at $(ts)"
kill $SSH_PID 2>/dev/null
wait $SSH_PID 2>/dev/null
rm -f "$ABORT_F"
log "FINAL $(state_dump)"
exit 0
