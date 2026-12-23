# Dispatch outcome — phone-watchdog-task-reset-experiment

Card: phone-watchdog-task-reset-experiment (OPS-2915)
Date: 2026-12-21, host con01, phone chaba-phone (HONOR NAA-LX2, 100.92.65.6)

## Result: INCONCLUSIVE — safety gate held, zero experiment commands fired

The phone never reached a natural locked/asleep state during the wait
window. Tony was actively using it ~13:20→13:55 +07 (focused app cycled
devin → chrome → filemanager → freeaRDP → opencode; only one ~60s lock
blip at 13:31:50, consumed by the sibling launcher-reset dispatch).
Per spec ("wait up to 20 minutes … otherwise report inconclusive/no-op";
actually waited ~35min) no FileReceiver pokes or task commands with real
IDs were fired. Production watchdog v3.7 was NEVER stopped — verified
active with healthy heartbeats all session. ssh :8022 and phoneapp :8000
probed ok throughout.

## What WAS produced (recon de-risks the retry)

Read-only probes while the phone was in use confirmed the experiment is
fully executable on retry:

- `am stack list` works on MagicOS 9 — RootTask/taskId map captured.
- `am task focus <taskId>` EXISTS (→ `setFocusedTask`, recents-focus
  semantics; arg = taskId, launcher = **2**).
- `am stack remove <rootTaskId>` EXISTS (→ `runRootTaskRemove`; termux
  residual = **969**, both ids coincide).
- Termux task = taskId/rootTaskId **969** (com.termux TermuxActivity);
  launcher/home = taskId **2** / rootTaskId **1**
  (com.hihonor.android.launcher UniHomeLauncher, type=home).
- Baseline freeze paths: uid_10218=0, pid_5347=0, pid_30573=1 (aux
  process frozen even while unlocked+in-use — non-critical, matches
  known transient pattern).
- Reusable safety/restore driver written:
  `docs/ssot/jobs/infrastructure/2026-12-21-phone-task-monitor.sh`
  (stops units, 7s state + 12s ssh/phoneapp sampling, aborts on
  unlock-bypass/freeze-streak×3/ssh-fail×2, trap-restores; never run).
- Full evidence + retry recipe:
  `docs/ssot/jobs/infrastructure/2026-12-21-phone-task-reset-experiment.yml`

## Context that lowers this card's urgency

Sibling card phone-watchdog-explicit-launcher-reset-experiment finished
VERIFIED-POSITIVE at 13:40: generic `am start -f 0x10000000 -a MAIN -c
HOME` reorders tasks behind the secure keyguard (<1s to UniHomeLauncher
top/focused, keyguard engaged). The v3.8 reorder mechanism is already
proven — `am task focus`/`am stack remove` are alternative primitives
worth testing only for semantic advantages (task removal vs reorder),
not blockers. Recommend either a cheap retry dispatch at a natural
night lock, or folding the test into the v3.8 design card.

## How to verify

1. `docs/ssot/jobs/infrastructure/2026-12-21-phone-task-reset-experiment.yml`
   — status inconclusive, recon_findings, retry_recipe sections.
2. `systemctl --user is-active phone-watchdog.service phone-watchdog.timer`
   on idc03 → active/active (never touched); `tail
   ~/.local/state/phone-watchdog.log` → v3.7 heartbeats through 13:52.
3. Card comms on phone-watchdog-task-reset-experiment.

spec_coverage:
  - item: "Baseline wakefulness/keyguard/top task/focus, all uid_10218 cgroup.freeze paths, ssh :8022, phoneapp :8000"
    status: done
    note: "polled ~35min via adb dumpsys; freeze paths sampled 13:55 (uid_10218=0 pid_5347=0 pid_30573=1); ssh+phoneapp ok every check"
  - item: "Wait up to 20min for natural locked/asleep; else inconclusive/no-op"
    status: done
    note: "waited ~35min (13:20-13:55); phone stayed Awake+unlocked/in-use; one 60s lock blip consumed by sibling dispatch; reported inconclusive per gate"
  - item: "Stop timer+service only for short controlled window, restart via trap/finally; do not edit watchdog script"
    status: not-done
    note: "window never qualified — units never stopped; monitor script prepared with trap-restore for retry"
  - item: "Recreate production residual once with exact NONFOCUS_THAW if needed; confirm TermuxActivity top"
    status: not-done
    note: "no window — residual state moot; TermuxActivity t969 confirmed present in task map"
  - item: "am stack list / dumpsys task info to identify launcher and com.termux task IDs"
    status: done
    note: "DONE read-only: launcher taskId=2/rootTaskId=1, termux taskId=rootTaskId=969 — see yml recon_findings"
  - item: "am task focus <launcherTaskId> after FileReceiver poke; 15s sampling"
    status: not-done
    note: "verb confirmed present (runTaskFocus→setFocusedTask) but untested behind keyguard — needs locked window"
  - item: "am stack remove <termuxTaskId> after poke if focus fails; ≤3 cycles"
    status: not-done
    note: "verb confirmed present (runRootTaskRemove, arg=rootTaskId=969) but untested — needs locked window"
  - item: "Restart service+timer, confirm v3.7, observe 60s production"
    status: done
    note: "trivially satisfied — production never stopped; v3.7 heartbeats verified through 13:52+"
  - item: "Success criteria / failure modes for v3.8 decision"
    status: not-done
    note: "no task command executed — success/failure undetermined; sibling's launcher-start already gives v3.8 a proven reorder primitive"
  - item: "Comm 'no-op:' if no repo commit; exact commands/IDs/timestamps/transcript"
    status: done
    note: "repo commits produced (monitor .sh + jobs .yml + this doc); IDs/commands/timestamps in yml"

lessons:
  - "Sibling dispatches on the same phone serialize badly: the 13:31:50 lock blip was consumed entirely by phone-watchdog-explicit-launcher-reset-experiment — check sibling card status before committing to a wait."
  - "chaba-phone screen_off_timeout=600000 (10min) + stay_on_while_plugged_in=15 + charging — idle-unlocked stretches can stay Awake for 10+min; 'natural lock' may take much longer than the 20min gate when Tony is around."
  - "`am task focus <taskId>` and `am stack remove <rootTaskId>` both exist on MagicOS 9 shell — bare-invocation 'Argument expected' vs 'unknown command' probes map the verb surface with zero side effects."
  - "`am task focus -1/0` prints 'Setting focus to task N' even for nonexistent tasks — always verify mFocusedApp after; it was a confirmed no-op."
  - "On this device `am stack list` RootTask id==taskId for standard tasks but the home stack is RootTask id=1 containing taskId=2 — `am stack remove` wants the ROOT id, `am task focus` wants the TASK id; don't conflate."
