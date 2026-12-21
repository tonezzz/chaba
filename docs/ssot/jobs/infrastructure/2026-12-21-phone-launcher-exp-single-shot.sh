#!/usr/bin/env bash
# phone-launcher-exp-single-shot.sh — REMAINDER run for OPS-2914 spec-gap:
# complete ONE full single-shot isolation window (poke -> ~2s -> ONE launcher
# start -> sample >=15s, no further pokes). Same safety shape as
# 2026-12-21-phone-launcher-exp.sh EXCEPT the freeze-streak abort is scoped
# to NODE-CRITICAL freeze only:
#   abort if /sys/fs/cgroup/uid_10218/cgroup.freeze=1 (whole-uid) OR
#          uid_10218/pid_5347/cgroup.freeze=1 (sshd/python host) persists
#          across 3 consecutive samples.
# Rationale: prior run (13:32) proved non-critical aux pid_23155 freezing is
# the EXPECTED CachedFreezer behavior once pokes stop and Termux is STOPped —
# it aborted the window at ~8s before the spec'd >=15s sampling completed.
# Non-critical freeze streaks are still logged every sample; reachability is
# still guarded by the ssh/phoneapp loop (2 consecutive ssh fails -> abort)
# and the Awake+unlocked/keyguard-dismissed abort is unchanged.
# Runs ON idc03. trap restores phone-watchdog.service + .timer on ANY exit.
set -u
CYCLES=${1:-2}
LOG=${2:-$HOME/.local/state/phone-launcher-exp-ss.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=$(mktemp /tmp/phone-launcher-exp-ss-abort.XXXXXX)
rm -f "$ABORT_F"

mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# EXACT copy of NONFOCUS_THAW from deployed phone-watchdog.sh v3.7 (line 229).
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'
PROD_POKE="input keyevent KEYCODE_WAKEUP; $NONFOCUS_THAW"
HOME_START='am start -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.HOME'
LAUNCHER_COMP='com.hihonor.android.launcher/com.hihonor.android.launcher.unihome.UniHomeLauncher'
EXPL_START="am start -f 0x10200000 -n $LAUNCHER_COMP"

restore(){
  systemctl --user start phone-watchdog.service >/dev/null 2>&1
  systemctl --user start phone-watchdog.timer >/dev/null 2>&1
  log "RESTORE phone-watchdog.service+timer start issued at $(ts)"
}
trap restore EXIT INT TERM

EP=$(cat "$EPFILE" 2>/dev/null)
[ -z "$EP" ] && EP="$PHONE_TS:5555"
timeout 8 "$ADB" connect "$EP" >/dev/null 2>&1
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null)" = "device" ] || EP="$PHONE_TS:5555"
log "EP=$EP cycles=$CYCLES single-shot-remainder"

state_dump(){
  timeout 15 "$ADB" -s "$EP" shell '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power | grep -m1 "mWakefulness="
    dumpsys window | grep -m1 "mDreamingLockscreen="
    dumpsys window | grep -m1 "mFocusedApp="
    dumpsys activity activities | grep -m3 "ResumedActivity"
  ' 2>/dev/null | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

is_termux_top(){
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

crit_streak=0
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
    # node-critical freeze only: whole-uid parent OR pid_5347 (sshd/python host)
    if echo "$out" | grep -qE "uid_10218/cgroup\.freeze=1|pid_5347/cgroup\.freeze=1"; then
      crit_streak=$((crit_streak+1))
    else
      crit_streak=0
    fi
    if echo "$out" | grep -q "cgroup.freeze=1"; then
      echo "$(ts) ${label}_NOTE non-critical-or-critical freeze=1 present (crit_streak=$crit_streak)" >> "$LOG"
    fi
    if [ "$crit_streak" -ge 3 ]; then
      echo "$(ts) ABORT ${label}: node-critical cgroup.freeze=1 across $crit_streak samples" >> "$LOG"
      touch "$ABORT_F"; return 1
    fi
    sleep 1
  done
  return 0
}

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

# re-verify lock state after watchdog stop before ANY poke — the 14:05 run
# showed Asleep->unlocked can happen in ~3s; never poke an unlocked phone
recheck=$(state_dump)
case "$recheck" in
  *mWakefulness=Awake*mDreamingLockscreen=false*|*mDreamingLockscreen=false*mWakefulness=Awake*)
    log "ABORT post-stop recheck: phone Awake+unlocked - no pokes sent"; touch "$ABORT_F"; kill $SSH_PID 2>/dev/null; exit 1 ;;
esac
log "POST_STOP_RECHECK $recheck"

if ! is_termux_top; then
  log "PRE_STATE Termux not top/focused - sending one production poke to recreate residual at $(ts)"
  timeout 12 "$ADB" -s "$EP" shell "$PROD_POKE" >/dev/null 2>&1
  sleep 4
  log "POST_POKE_STATE $(state_dump)"
fi

launch_mode=generic
success=0
for c in $(seq 1 "$CYCLES"); do
  [ -f "$ABORT_F" ] && break
  if [ "$launch_mode" = generic ]; then LAUNCH_CMD="$HOME_START"; else LAUNCH_CMD="$EXPL_START"; fi
  log "CYCLE#$c mode=$launch_mode start=$(ts)"
  timeout 12 "$ADB" -s "$EP" shell "$PROD_POKE" >/dev/null 2>&1
  log "CYCLE#$c POKE rc=$?"
  sleep 2
  # re-check lock state immediately before LAUNCH — abort if phone unlocked
  # during the poke+sleep gap (14:05 run showed a 3s Asleep->unlocked race)
  prelaunch=$(state_dump)
  case "$prelaunch" in
    *mWakefulness=Awake*mDreamingLockscreen=false*|*mDreamingLockscreen=false*mWakefulness=Awake*)
      log "CYCLE#$c ABORT pre-launch: phone Awake+unlocked - launcher start NOT issued"; touch "$ABORT_F"; break ;;
  esac
  lout=$(timeout 12 "$ADB" -s "$EP" shell "$LAUNCH_CMD" 2>&1)
  lrc=$?
  log "CYCLE#$c LAUNCH rc=$lrc out=$(echo "$lout" | tr '\n' '|')"
  if [ "$launch_mode" = generic ] && { [ "$lrc" != 0 ] || echo "$lout" | grep -qiE "error|exception|denied"; }; then
    launch_mode=explicit
    log "CYCLE#$c generic HOME intent failed at am level - switching to explicit component"
  fi
  # >=15s isolation window (18s requested -> ~10-12 samples at ~1.5-2s cadence)
  sample_window "C${c}" 18 || break
  now_out=$(state_dump)
  log "CYCLE#$c POST_WINDOW $now_out"
  termux_top=0
  echo "$now_out" | grep -qE "mFocusedApp=ActivityRecord\{[^}]*com\.termux|topResumedActivity=ActivityRecord\{[^}]*com\.termux" && termux_top=1
  if [ "$termux_top" = 0 ] && echo "$now_out" | grep -q "mDreamingLockscreen=true"; then
    log "CYCLE#$c RESULT: non-Termux top/focused with keyguard still engaged - SUCCESS candidate"
    success=1
    break
  fi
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
