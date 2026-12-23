#!/usr/bin/env bash
# phone-task-monitor.sh — safety wrapper for the task-reset experiment.
# Runs ON idc03, fully detached (nohup). Stops phone-watchdog.timer+service,
# samples device state + ssh/phoneapp until MAX seconds or an abort file
# appears, then ALWAYS restarts both units via trap.
#
# The experiment driver (agent via ssh) pokes/tasks the phone while this
# monitor guards. Abort file: /tmp/phone-task-exp-abort — `touch` it to
# end the window early and restore production.
#
# v2 (2026-12-21, spec-gap dispatch): freeze abort scoped to the critical
# paths only — uid_10218 aggregate + pid_5347 (the main Termux process
# whose freeze kills reachability). Aux-pid freezes (e.g. pid_13540,
# pid_30573) are a KNOWN benign cached-process pattern seen even while
# unlocked+in use; the v1 blanket `cgroup.freeze=1` grep false-aborted a
# healthy window on exactly that. ssh-fail x2 remains the backstop for
# any freeze that actually breaks reachability.
#
# Usage: nohup bash phone-task-monitor.sh <max_seconds> <log> &
set -u
MAX=${1:-600}
LOG=${2:-$HOME/.local/state/phone-task-exp.log}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=/tmp/phone-task-exp-abort
STATE_DIR=$(dirname "$LOG")
mkdir -p "$STATE_DIR"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

adbsh(){ timeout 15 "$ADB" -s "$EP" shell "$1" 2>/dev/null; }

restore(){
  systemctl --user start phone-watchdog.service >/dev/null 2>&1
  systemctl --user start phone-watchdog.timer >/dev/null 2>&1
  log "RESTORE phone-watchdog.service+timer start issued at $(ts)"
}
trap restore EXIT INT TERM

rm -f "$ABORT_F"

# --- endpoint ---
EP=$(cat "$EPFILE" 2>/dev/null)
[ -z "$EP" ] && EP="$PHONE_TS:5555"
timeout 8 "$ADB" connect "$EP" >/dev/null 2>&1
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null)" = "device" ] || EP="$PHONE_TS:5555"
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null)" != "device" ] && { log "ABORT no adb endpoint"; exit 1; }
log "MONITOR EP=$EP max=${MAX}s"

state_dump(){
  adbsh '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $f=$(cat $f 2>/dev/null)"; done
    dumpsys power 2>/dev/null | grep -m1 "mWakefulness="
    dumpsys window 2>/dev/null | grep -m1 "mDreamingLockscreen="
    dumpsys window 2>/dev/null | grep -m1 "mFocusedApp="
    dumpsys activity activities 2>/dev/null | grep -m3 "ResumedActivity"
  ' | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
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
  local fs=0 ul=0 out
  while [ ! -f "$ABORT_F" ]; do
    out=$(state_dump)
    echo "$(ts) SAMPLE $out" >> "$LOG"
    case "$out" in
      *mWakefulness=Awake*mDreamingLockscreen=false*|*mDreamingLockscreen=false*mWakefulness=Awake*)
        ul=$((ul+1)) ;;
      *) ul=0 ;;
    esac
    if [ "$ul" -ge 2 ]; then
      echo "$(ts) ABORT phone Awake+unlocked/keyguard-bypassed mid-window" >> "$LOG"
      touch "$ABORT_F"; return 0
    fi
    # v2: abort only on CRITICAL freeze — uid_10218 aggregate or the main
    # Termux pid_5347. Aux pid freezes are benign (see header).
    if echo "$out" | grep -qE "uid_10218/cgroup\.freeze=1|pid_5347/cgroup\.freeze=1"; then fs=$((fs+1)); else fs=0; fi
    if [ "$fs" -ge 3 ]; then
      echo "$(ts) ABORT sustained critical cgroup.freeze=1 across $fs samples" >> "$LOG"
      touch "$ABORT_F"; return 0
    fi
    sleep 7
  done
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

# --- pre-flight: ssh must work and phone must be locked/asleep ---
r=$(ssh_probe)
log "PRE_SSH $r"
[ "$r" = fail ] && { log "ABORT pre-flight ssh already failing"; exit 1; }
pre=$(state_dump)
log "PRE $pre"
case "$pre" in
  *mDreamingLockscreen=true*|*mWakefulness=Asleep*|*mWakefulness=Dozing*) ;;
  *) log "ABORT pre-flight: phone not confirmed locked/asleep"; exit 1 ;;
esac

log "BASELINE_SAMPLE $(state_dump)"
log "STOP phone-watchdog.timer+service at $(ts)"
systemctl --user stop phone-watchdog.timer >/dev/null 2>&1
systemctl --user stop phone-watchdog.service >/dev/null 2>&1
sleep 1
log "post-stop is-active service=$(systemctl --user is-active phone-watchdog.service 2>/dev/null) timer=$(systemctl --user is-active phone-watchdog.timer 2>/dev/null)"

sample_loop & SAMP_PID=$!
ssh_loop & SSH_PID=$!

# main wait: until MAX elapsed or abort file
end=$(( $(date +%s) + MAX ))
while [ "$(date +%s)" -lt "$end" ] && [ ! -f "$ABORT_F" ]; do
  sleep 5
done
aborted=0; [ -f "$ABORT_F" ] && aborted=1
log "MONITOR_DONE aborted=$aborted at $(ts)"
kill $SAMP_PID $SSH_PID 2>/dev/null
wait $SAMP_PID $SSH_PID 2>/dev/null
rm -f "$ABORT_F"
log "FINAL $(state_dump)"
exit 0
