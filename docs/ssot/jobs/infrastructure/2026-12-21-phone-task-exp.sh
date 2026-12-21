#!/usr/bin/env bash
# phone-task-exp.sh — experiment driver for card
# phone-watchdog-task-reset-experiment-spec-gap. Runs ON idc03 under nohup,
# in parallel with phone-task-monitor.sh (which owns stop/guard/restore of
# phone-watchdog.timer+service and the abort file /tmp/phone-task-exp-abort).
#
# Sequence (parent card spec method steps 2-4):
#   wait for monitor to stop units -> confirm residual (TermuxActivity top)
#   -> recreate via exact deployed NONFOCUS_THAW if needed
#   -> resolve task IDs from `am stack list`
#   -> CYCLE A (unless SKIP_FOCUS=1): poke + `am task focus <launcherTaskId>`
#      + ~15s dense sample
#   -> CYCLES B-D (only if A fails or skipped): poke +
#      `am stack remove <termuxRootTaskId>` + ~15s dense sample, max 3
#   -> touch abort file so the monitor trap-restores production.
#
# v2 fixes (2026-12-21 window 2): RootTask id is field $2 of the
# `am stack list` header (v1 used $3 = bounds=... and would have passed a
# garbage arg to `am stack remove`); state_dump greps aligned with the
# monitor's proven `ResumedActivity` pattern; SKIP_FOCUS env skips the
# already-tested cycle A.
#
# Safety: never edits phone files, never force-stops com.termux, never
# touches keyguard. Only `am` task verbs + the exact production poke.
set -u
MAX=${1:-600}
LOG=${2:-$HOME/.local/state/phone-task-exp-driver.log}
SKIP_FOCUS=${SKIP_FOCUS:-0}
ADB=$HOME/platform-tools/adb
EPFILE=$HOME/.local/state/phone-watchdog.adb-endpoint
PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
KEY=$HOME/.ssh/id_ed25519_phone
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"
ABORT_F=/tmp/phone-task-exp-abort
DONE_F=/tmp/phone-task-exp-done
mkdir -p "$(dirname "$LOG")"
ts(){ date -Is; }
log(){ echo "$(ts) $*" >> "$LOG"; }

# exact deployed v3.7 NONFOCUS_THAW (2026-12-21-phone-watchdog-v37-deployed.sh:229)
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'

EP=$(cat "$EPFILE" 2>/dev/null); [ -z "$EP" ] && EP="$PHONE_TS:5555"
timeout 8 "$ADB" connect "$EP" >/dev/null 2>&1
[ "$(timeout 8 "$ADB" -s "$EP" get-state 2>/dev/null)" = "device" ] || { log "ABORT no adb endpoint"; exit 1; }

adbsh(){ timeout 15 "$ADB" -s "$EP" shell "$1" 2>/dev/null; }
poke(){ adbsh "$NONFOCUS_THAW"; }

state_dump(){
  adbsh '
    for f in /sys/fs/cgroup/uid_10218/cgroup.freeze /sys/fs/cgroup/uid_10218/*/cgroup.freeze; do [ -f "$f" ] && echo "FRZ $(basename $(dirname $f))/$(basename $f)=$(cat $f 2>/dev/null)"; done
    dumpsys power 2>/dev/null | grep -m1 "mWakefulness="
    dumpsys window 2>/dev/null | grep -m1 "mDreamingLockscreen="
    dumpsys window 2>/dev/null | grep -m1 "mFocusedApp="
    dumpsys activity activities 2>/dev/null | grep -m3 "ResumedActivity"
  ' | tr "\n" ";" | sed "s/;;*/;/g;s/;*$//"
}

resolve_ids(){ # prints "termux_task termux_root launch_task launch_root"
  adbsh 'am stack list 2>/dev/null' | awk '
    /^RootTask id=/ { root=$2; sub("id=","",root) }
    /taskId=/ {
      tid=$1; sub("taskId=","",tid); sub(":","",tid)
      if ($0 ~ /com\.termux\//) { tt=tid; tr=root }
      if ($0 ~ /com\.hihonor\.android\.launcher\//) { lt=tid; lr=root }
    }
    END { print tt+0, tr+0, lt+0, lr+0 }'
}

sample15(){ # $1=label — 12 samples ~1.4s apart
  local i out
  for i in $(seq 1 12); do
    [ -f "$ABORT_F" ] && { log "sample aborted (abort file)"; return 0; }
    out=$(state_dump)
    log "SAMPLE[$1] $i $out"
    sleep 1
  done
}

ssh_probe(){
  if timeout 12 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null; then echo ok
  elif timeout 12 ssh $SSHOPT tony@$PHONE_LAN true 2>/dev/null; then echo ok-lan
  else echo fail; fi
}
phoneapp_probe(){ curl -s --max-time 6 -o /dev/null -w '%{http_code}' http://100.92.65.6:8000/status.json 2>/dev/null || echo curlfail; }

termux_top(){ # rc0 if mFocusedApp or ResumedActivity mentions com.termux
  local out; out=$(adbsh 'dumpsys window | grep -m1 mFocusedApp=; dumpsys activity activities | grep -m3 "ResumedActivity"')
  case "$out" in *com.termux*) return 0 ;; *) return 1 ;; esac
}

# --- wait for monitor to stop the units (it does its own pre-flight first) ---
log "DRIVER start max=${MAX}s ep=$EP skip_focus=$SKIP_FOCUS"
end=$(( $(date +%s) + 90 ))
while systemctl --user is-active --quiet phone-watchdog.service 2>/dev/null; do
  [ "$(date +%s)" -gt "$end" ] && { log "ABORT watchdog.service still active after 90s — monitor not running?"; exit 1; }
  sleep 2
done
log "watchdog.service inactive — controlled window open"
sleep 2

log "BASELINE $(state_dump)"
log "IDS $(resolve_ids)"

# --- residual check / recreate if needed ---
if termux_top; then
  log "RESIDUAL already present (TermuxActivity top) — no recreate needed"
else
  log "RESIDUAL absent — recreating with exact deployed NONFOCUS_THAW"
  adbsh "input keyevent KEYCODE_WAKEUP; $NONFOCUS_THAW"
  sleep 3
  log "POST_RECREATE $(state_dump)"
fi

read TT TR LT LR <<< "$(resolve_ids)"
log "RESOLVED termux_task=$TT termux_root=$TR launch_task=$LT launch_root=$LR"
if [ "$TT" = 0 ] || [ "$LT" = 0 ]; then
  log "ABORT task IDs not confidently resolved — per spec do not guess/remove"
  touch "$ABORT_F"; exit 1
fi

focus_failed=1

# --- CYCLE A: am task focus <launcherTaskId> after poke (skippable) ---
if [ "$SKIP_FOCUS" != 1 ]; then
  log "CYCLE_A begin: poke -> sleep 2 -> am task focus $LT"
  poke; sleep 2
  log "CMD am task focus $LT -> $(adbsh "am task focus $LT" 2>&1 | tr '\n' ' ')"
  sample15 focus
  log "PROBE_A ssh=$(ssh_probe) phoneapp=$(phoneapp_probe)"
  if termux_top; then
    log "CYCLE_A result: FAIL — TermuxActivity still top/focused"
  else
    log "CYCLE_A result: SUCCESS — top/focus moved off Termux"
    focus_failed=0
  fi
else
  log "CYCLE_A skipped (SKIP_FOCUS=1 — already tested FAIL in window 1)"
fi

# --- CYCLES B-D: poke + am stack remove <termuxRootTaskId>, max 3 ---
if [ "$focus_failed" = 1 ] && termux_top; then
  for i in 1 2 3; do
    [ -f "$ABORT_F" ] && { log "abort file present — stopping cycles"; break; }
    # re-resolve: task IDs may have changed after removal/recreate
    read TT TR LT LR <<< "$(resolve_ids)"
    log "CYCLE_B$i ids termux_task=$TT termux_root=$TR launch_task=$LT"
    if [ "$TR" = 0 ]; then
      log "CYCLE_B$i: termux task absent from stack list — nothing to remove"
      break
    fi
    log "CYCLE_B$i: poke -> sleep 2 -> am stack remove $TR"
    poke; sleep 2
    log "CMD am stack remove $TR -> $(adbsh "am stack remove $TR" 2>&1 | tr '\n' ' ')"
    sample15 "remove$i"
    log "PROBE_B$i ssh=$(ssh_probe) phoneapp=$(phoneapp_probe)"
    log "CYCLE_B$i post ids $(resolve_ids)"
    if ! termux_top; then
      log "CYCLE_B$i result: SUCCESS — top/focus off Termux (or task gone)"
      break
    fi
    log "CYCLE_B$i result: Termux still top — continuing"
  done
fi

log "DRIVER done — touching abort file for monitor restore"
touch "$ABORT_F"
touch "$DONE_F"
exit 0
