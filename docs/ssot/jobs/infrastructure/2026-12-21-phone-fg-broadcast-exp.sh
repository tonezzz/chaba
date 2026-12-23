#!/usr/bin/env bash
# phone-fg-broadcast-exp.sh — controlled FLAG_RECEIVER_FOREGROUND broadcast thaw test.
# Runs ON idc03. Card: phone-watchdog-foreground-broadcast-experiment.
#
# SPEC DEVIATION (documented): the card names com.termux/.app.TermuxOpenReceiver,
# but live dumpsys evidence (2026-12-21 ~11:34 +07) shows that receiver is
# exported=false with NO intent-filter — `am broadcast` from shell (uid 2000) is
# DENIED at enqueue ("Permission Denial ... is not exported from uid 10218"),
# so it can never reach the app frozen or not. The ONLY broadcast receiver in
# uid 10218 reachable from shell is
#   com.termux.api/androidx.profileinstaller.ProfileInstallReceiver
# (exported=true, requiredPermission=android.permission.DUMP which shell holds;
# verified DELIVERED in dumpsys activity broadcasts). It runs in the
# com.termux.api process (pid_9302, cgroup uid_10218/pid_9302) — NOT the
# pid_5347 cgroup that hosts sshd/python services. The window therefore tests
# the card's actual question — does FLAG_RECEIVER_FOREGROUND delivery unfreeze
# a frozen uid-10218 process — against the only deliverable receiver, while
# still recording TermuxOpenReceiver denials for the spec'd command.
#
# Broadcast-only loop (NO keyevents, NO FileReceiver pokes):
#   every ~5s: am broadcast --receiver-foreground -a
#     androidx.profileinstaller.action.SKIP_FILE
#     -n com.termux.api/androidx.profileinstaller.ProfileInstallReceiver
# TermuxOpenReceiver fg broadcast sent once at window start and once at end
# (enqueue-time denial is state-independent; spam adds nothing).
# Samples all uid_10218 freeze files + wakefulness/lock/focus every ~6s,
# ssh+phoneapp every ~20s, raw logcat (main+system) for the window.
# trap restores phone-watchdog.service + .timer on ANY exit.
set -u
DUR=${1:-150}
LOG=${2:-$HOME/.local/state/phone-fg-broadcast-exp.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=$(mktemp /tmp/phone-fg-bcast-abort.XXXXXX)
rm -f "$ABORT_F"
LCAT=${LOG%.log}-logcat.txt

mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# Thaw probe: only shell-reachable receiver in uid 10218 (see header).
BCMD='am broadcast --receiver-foreground -a androidx.profileinstaller.action.SKIP_FILE -n com.termux.api/androidx.profileinstaller.ProfileInstallReceiver'
# Spec'd component — expected Permission Denial at enqueue every time.
SPEC_BCAST='am broadcast --receiver-foreground -a android.intent.action.VIEW -d file:///nonexistent -n com.termux/.app.TermuxOpenReceiver'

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
log "EP=$EP dur=${DUR}s bcast=fg->ProfileInstallReceiver spec=TermuxOpenReceiver"

# Emits: FRZ <path>=<0|1> ... ; wakefulness ; lockscreen ; focused ; resumed
state_dump(){
  timeout 15 "$ADB" -s "$EP" shell '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power | grep -m1 "mWakefulness="
    dumpsys window | grep -m1 "mDreamingLockscreen="
    dumpsys window | grep -m1 "mFocusedApp="
    dumpsys activity activities | grep -m3 "ResumedActivity"
  ' 2>/dev/null | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

# node-critical freeze = parent cgroup or the pid_5347 cgroup (hosts sshd/python).
# pid_9302 (com.termux.api) is the broadcast TARGET and is chronically frozen
# even during active use — it is logged but does NOT drive the abort streak.
node_frozen(){
  case "$1" in
    *"uid_10218/cgroup.freeze=1"*|*"uid_10218/pid_5347/cgroup.freeze=1"*) return 0 ;;
    *) return 1 ;;
  esac
}

ssh_probe(){
  if timeout 12 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null; then echo ok
  elif timeout 12 ssh $SSHOPT tony@$PHONE_LAN true 2>/dev/null; then echo ok-lan
  else echo fail; fi
}

phoneapp_probe(){
  curl -s --max-time 6 -o /dev/null -w '%{http_code}' http://100.92.65.6:8000/status.json 2>/dev/null || echo curlfail
}

sample_loop(){
  local fs=0 ul=0 out prev=""
  while [ ! -f "$ABORT_F" ]; do
    out=$(state_dump)
    echo "$(ts) SAMPLE $out" >> "$LOG"
    # log freeze-state transitions per cgroup (thaw evidence)
    if [ -n "$prev" ]; then
      local a b
      a=$(echo "$prev" | grep -oE "FRZ [^;]+" | sort); b=$(echo "$out" | grep -oE "FRZ [^;]+" | sort)
      [ "$a" != "$b" ] && log "FREEZE-CHANGE prev=[$a] now=[$b]"
    fi
    prev="$out"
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
    # spec abort: node-critical freeze persists across 3 consecutive samples
    if node_frozen "$out"; then fs=$((fs+1)); else fs=0; fi
    if [ "$fs" -ge 3 ]; then
      echo "$(ts) ABORT node-critical cgroup.freeze=1 across $fs samples" >> "$LOG"
      touch "$ABORT_F"; exit 0
    fi
    sleep 5
  done
}

ssh_loop(){
  local ss=0 r p
  while [ ! -f "$ABORT_F" ]; do
    r=$(ssh_probe); p=$(phoneapp_probe)
    echo "$(ts) SSH $r phoneapp=$p" >> "$LOG"
    case "$r" in ok|ok-lan) ss=0 ;; *) ss=$((ss+1)) ;; esac
    # spec abort threshold: ssh fails twice
    if [ "$ss" -ge 2 ]; then
      echo "$(ts) ABORT sustained ssh failure across $ss probes" >> "$LOG"
      touch "$ABORT_F"; exit 0
    fi
    sleep 20
  done
}

# --- pre-flight: ssh must already work, phone must be locked/asleep ---
pre_ssh=$(ssh_probe)
log "PRE_SSH $pre_ssh"
if [ "$pre_ssh" = fail ]; then
  log "ABORT pre-flight: ssh already failing before control - refusing window"
  exit 1
fi

pre=$(state_dump)
log "PRE $pre"
case "$pre" in
  *mDreamingLockscreen=true*|*mWakefulness=Asleep*|*mWakefulness=Dozing*) ;;
  *) log "ABORT pre-flight: phone not confirmed locked/asleep - refusing to broadcast"; exit 1 ;;
esac

log "BASELINE_SAMPLE $(state_dump)"
log "STOP phone-watchdog.timer+service at $(ts)"
systemctl --user stop phone-watchdog.timer >/dev/null 2>&1
systemctl --user stop phone-watchdog.service >/dev/null 2>&1
sleep 1
log "post-stop is-active service=$(systemctl --user is-active phone-watchdog.service 2>/dev/null) timer=$(systemctl --user is-active phone-watchdog.timer 2>/dev/null)"

sample_loop & SAMP_PID=$!
ssh_loop & SSH_PID=$!

# spec'd component broadcast at window start (expect enqueue-time denial)
sout=$(timeout 12 "$ADB" -s "$EP" shell "$SPEC_BCAST" 2>&1); src=$?
log "SPEC_BCAST_START rc=$src out=$(echo "$sout" | tr '\n' '|' | head -c 300)"

# start raw logcat capture for the window (cleared first for a clean slice)
timeout 8 "$ADB" -s "$EP" logcat -c >/dev/null 2>&1
timeout $((DUR + 30)) "$ADB" -s "$EP" logcat -b main -b system -v threadtime > "$LCAT" 2>/dev/null &
LCAT_PID=$!

end=$(( $(date +%s) + DUR ))
i=0
while [ "$(date +%s)" -lt "$end" ] && [ ! -f "$ABORT_F" ]; do
  i=$((i+1))
  bout=$(timeout 12 "$ADB" -s "$EP" shell "$BCMD" 2>&1)
  rc=$?
  echo "$(ts) BCAST#$i rc=$rc out=$(echo "$bout" | tr '\n' '|' | head -c 300)" >> "$LOG"
  [ "$rc" != 0 ] && log "BCAST#$i adb rc=$rc (transport issue)"
  sleep 5
done

aborted=0; [ -f "$ABORT_F" ] && aborted=1
log "BCAST_LOOP_DONE iters=$i abort=$aborted at $(ts)"

# spec'd component broadcast at window end (confirm denial is state-independent)
sout=$(timeout 12 "$ADB" -s "$EP" shell "$SPEC_BCAST" 2>&1); src=$?
log "SPEC_BCAST_END rc=$src out=$(echo "$sout" | tr '\n' '|' | head -c 300)"

kill $LCAT_PID $SAMP_PID $SSH_PID 2>/dev/null
wait $SAMP_PID $SSH_PID 2>/dev/null
rm -f "$ABORT_F"
log "FINAL $(state_dump)"
exit 0
