#!/usr/bin/env bash
# phone-cyclic-launcher-exp.sh — cyclic FileReceiver-poke + launcher-reset
# stress test (card phone-watchdog-cyclic-launcher-reset-experiment).
# Runs ON idc03. Simulates the v3.8 candidate behind the secure keyguard:
# every routine NONFOCUS_THAW poke is followed ~2s later by the verified
# generic launcher HOME reset, cycled ~5s for DUR1 seconds (+EXT if clean).
#
#   per cycle: KEYCODE_WAKEUP + NONFOCUS_THAW -> sleep 2 -> HOME reset -> sleep ~2
#
# Parallel samplers: state every ~3s (wakefulness/dreaming/focus/top/freeze),
# ssh+phoneapp every ~12s. Abort -> ABORT_F -> trap restores watchdog.
#
# Abort conditions (spec): keyguard dismissed/bypassed (Awake +
# mDreamingLockscreen=false), node-critical cgroup.freeze=1
# (uid_10218 root or pid_5347) x3 consecutive samples, ssh fail x2,
# adb state stream dead >~45s. Aux pid freezes (e.g. pid_23155) are logged
# but do NOT abort.
#
# Usage: phone-cyclic-launcher-exp.sh [DUR1=180] [EXT=120] [WAIT_MAX=1500] [LOG]
# rc: 0 = experiment ran (clean or aborted), 2 = wait timeout inconclusive,
#     1 = pre-control failure (ssh already down / bad state)
set -u
DUR1=${1:-180}
EXT=${2:-120}
WAIT_MAX=${3:-1500}
LOG=${4:-$HOME/.local/state/phone-cyclic-launcher-exp.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=$(mktemp /tmp/phone-cyclic-exp-abort.XXXXXX)
rm -f "$ABORT_F"

mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# EXACT copy of NONFOCUS_THAW from deployed phone-watchdog.sh v3.7 (line 229,
# verified md5 7b0d43e6... on idc03 2026-12-21 ~14:07 +07).
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'
PROD_POKE="input keyevent KEYCODE_WAKEUP; $NONFOCUS_THAW"
HOME_START='am start -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.HOME'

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
log "EP=$EP dur1=${DUR1}s ext=${EXT}s wait_max=${WAIT_MAX}s"

refresh_ep(){ # re-read endpoint file; returns 0 if adb sees a device
  local nep; nep=$(cat "$EPFILE" 2>/dev/null)
  [ -n "$nep" ] && [ "$nep" != "$EP" ] && EP="$nep"
  timeout 4 "$ADB" connect "$EP" >/dev/null 2>&1
  [ "$(timeout 5 "$ADB" -s "$EP" get-state 2>/dev/null)" = "device" ]
}

state_dump(){
  timeout 15 "$ADB" -s "$EP" shell '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power | grep -m1 "mWakefulness="
    dumpsys window | grep -m1 "mDreamingLockscreen="
    dumpsys window | grep -m1 "mFocusedApp="
    dumpsys activity activities | grep -m3 "ResumedActivity"
  ' 2>/dev/null | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

locked_or_asleep(){ # rc 0 if sample shows locked keyguard or asleep/dozing
  case "$1" in
    *mDreamingLockscreen=true*|*mWakefulness=Asleep*|*mWakefulness=Dozing*) return 0 ;;
  esac
  return 1
}

keyguard_bypassed(){ # rc 0 if Awake while keyguard NOT dreaming = unlocked/in-use
  case "$1" in
    *mWakefulness=Awake*mDreamingLockscreen=false*) return 0 ;;
  esac
  return 1
}

critical_frozen(){ # rc 0 if uid_10218 root or node-critical pid_5347 frozen
  case "$1" in
    *"uid_10218/cgroup.freeze=1"*|*"pid_5347/cgroup.freeze=1"*) return 0 ;;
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

# background ssh/phoneapp probe loop; abort on 2 consecutive ssh fails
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

# background state sampler; abort on keyguard bypass, critical freeze x3,
# or dead adb stream (>15 empty samples ~45s)
sample_loop(){
  local i=0 out streak=0 empty=0 end
  end=$(( $(date +%s) + ${1:-400} ))
  while [ ! -f "$ABORT_F" ] && [ "$(date +%s)" -lt "$end" ]; do
    i=$((i+1))
    out=$(state_dump)
    if [ -z "$out" ]; then
      empty=$((empty+1))
      echo "$(ts) SAMPLE#$i EMPTY adb-state-stream" >> "$LOG"
      if [ "$empty" -ge 15 ]; then
        echo "$(ts) ABORT adb state stream dead across $empty samples" >> "$LOG"
        touch "$ABORT_F"; return 0
      fi
      sleep 2; continue
    fi
    empty=0
    echo "$(ts) SAMPLE#$i $out" >> "$LOG"
    if keyguard_bypassed "$out"; then
      echo "$(ts) ABORT keyguard dismissed/bypassed while Awake" >> "$LOG"
      touch "$ABORT_F"; return 0
    fi
    if critical_frozen "$out"; then streak=$((streak+1)); else streak=0; fi
    if [ "$streak" -ge 3 ]; then
      echo "$(ts) ABORT critical cgroup.freeze=1 across $streak consecutive samples" >> "$LOG"
      touch "$ABORT_F"; return 0
    fi
    sleep 2
  done
}

run_window(){ # seconds — one poke->sleep2->HOME->sleep2 cycle until end/abort
  local secs=$1 lout lrc cyc end
  cyc=$2
  end=$(( $(date +%s) + secs ))
  while [ "$(date +%s)" -lt "$end" ] && [ ! -f "$ABORT_F" ]; do
    cyc=$((cyc+1))
    timeout 12 "$ADB" -s "$EP" shell "$PROD_POKE" >/dev/null 2>&1
    log "CYCLE#$cyc POKE rc=$? at $(ts)"
    sleep 2
    lout=$(timeout 12 "$ADB" -s "$EP" shell "$HOME_START" 2>&1)
    lrc=$?
    log "CYCLE#$cyc HOME rc=$lrc out=$(echo "$lout" | tr '\n' '|')"
    sleep 2
  done
  echo "$cyc"
}

# ================= WAIT for natural lock/asleep (up to WAIT_MAX) =========
log "WAIT_PHASE start max=${WAIT_MAX}s"
deadline=$(( $(date +%s) + WAIT_MAX ))
proceed=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  refresh_ep || true
  out=$(state_dump)
  log "WAIT $(ts) ${out:-NO_STATE}"
  if [ -n "$out" ] && locked_or_asleep "$out"; then
    sleep 3
    out2=$(state_dump)
    log "WAIT_CONFIRM $(ts) ${out2:-NO_STATE}"
    if [ -n "$out2" ] && locked_or_asleep "$out2"; then proceed=1; break; fi
  fi
  sleep 27
done
if [ "$proceed" != 1 ]; then
  log "WAIT_TIMEOUT no natural lock/asleep within ${WAIT_MAX}s - inconclusive/no-op"
  exit 2
fi
log "LOCKED_CONFIRMED proceeding to controlled window at $(ts)"

# ================= pre-control checks =================
log "BASELINE_SAMPLE $(state_dump)"
r=$(ssh_probe); p=$(phoneapp_probe)
log "BASELINE_SSH $r phoneapp=$p"
case "$r" in ok|ok-lan) ;; *)
  log "ABORT pre-control: ssh already failing before control window"
  exit 1 ;;
esac

log "STOP phone-watchdog.timer+service at $(ts)"
systemctl --user stop phone-watchdog.timer >/dev/null 2>&1
systemctl --user stop phone-watchdog.service >/dev/null 2>&1
sleep 1
log "post-stop is-active service=$(systemctl --user is-active phone-watchdog.service 2>/dev/null) timer=$(systemctl --user is-active phone-watchdog.timer 2>/dev/null)"

ssh_loop & SSH_PID=$!
sample_loop $(( DUR1 + EXT + 60 )) & SMP_PID=$!

cyc=0
cyc=$(run_window "$DUR1" "$cyc")
cyc=${cyc:-0}
log "PHASE1_DONE cycles=$cyc abort=$([ -f "$ABORT_F" ] && echo 1 || echo 0) at $(ts)"

if [ ! -f "$ABORT_F" ] && [ "$EXT" -gt 0 ]; then
  log "PHASE2_EXTEND start +${EXT}s at $(ts)"
  cyc=$(run_window "$EXT" "$cyc")
  cyc=${cyc:-0}
  log "PHASE2_DONE total_cycles=$cyc abort=$([ -f "$ABORT_F" ] && echo 1 || echo 0) at $(ts)"
fi

aborted=0; [ -f "$ABORT_F" ] && aborted=1
log "LOOP_DONE total_cycles=$cyc abort=$aborted at $(ts)"
kill $SSH_PID $SMP_PID 2>/dev/null
wait $SSH_PID $SMP_PID 2>/dev/null
rm -f "$ABORT_F"
log "FINAL $(state_dump)"
exit 0
