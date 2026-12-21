# Dispatch outcome — phone-watchdog-task-reset-experiment-spec-gap

Card: phone-watchdog-task-reset-experiment-spec-gap (OPS-2922, remainder of
phone-watchdog-task-reset-experiment / OPS-2915)
Date: 2026-12-21, host mn01, phone chaba-phone (HONOR NAA-LX2, 100.92.65.6)

## Result: DONE — experiment executed, `am stack remove` VERIFIED, `am task focus` partial

The phone reached a natural locked state ~14:38 +07 while Tony was away.
Two controlled windows ran on idc03 under the trap-restore monitor; the
production residual (TermuxActivity t969 frontmost behind
mDreamingLockscreen=true) was already in place both times — no recreation
needed.

**Window 1 (14:46:35–14:47:13, `am task focus` test):** poke →
`am task focus 2` → topResumedActivity flipped Termux→UniHomeLauncher t2
and stayed there ≥19s, but mFocusedApp (window focus) stayed Termux
throughout. Verdict: PARTIAL/insufficient — weaker than the sibling's
verified `am start -a MAIN -c HOME` which moves both. Window closed early
by a monitor v1 false-abort (aux pid_13540 freeze — benign pattern).

**Window 2 (14:48:46–14:49:38, `am stack remove` test):** poke →
`am stack remove 969` → empty output; within ~1s the com.termux task was
GONE from `am stack list` (post ids `0 0 2 1`), mFocusedApp=null,
ResumedActivity=UniHomeLauncher t2 for the full ~27s+ window.
mDreamingLockscreen=true every sample — keyguard never bypassed.
uid_10218/pid_5347 freeze=0 throughout; ssh :8022 ok, phoneapp :8000=200.
One cycle of ≤3 needed → **SUCCESS per the card's v3.8 criteria.**

Production v3.7 restored by monitor trap at 14:49:38 (daemon start +
ssh recovery logged); ~60s observe clean, units active/active. Post-
restore pokes recreated the residual as NEW task t2171 — confirms taskIds
are dynamic and that remove doesn't break the poke→recreate path.

## v3.8 decision input

- `am stack remove <termuxRootTaskId>` (arg = ROOT id) is a verified
  zero-install primitive that fully clears the residual task behind the
  secure keyguard. It is a RESET not prevention — next poke recreates
  TermuxActivity — so steady-state use needs pairing with a non-activity
  poke path (sibling Termux:Widget experiment) or remove-after-poke
  ordering.
- `am task focus <launcherTaskId>` (arg = TASK id) moves topResumed but
  not mFocusedApp — insufficient alone.
- `am start -a MAIN -c HOME` (sibling-verified) remains the proven
  reorder primitive; stack-remove is the verified elimination primitive.

## Sibling coordination

phone-watchdog-termux-widget-thaw-experiment (con01) was still running;
posted a hold-request comm at 14:42 — it never fired a window during
14:46–14:50. cyclic-launcher-reset had finished 14:40.

## How to verify

1. `docs/ssot/jobs/infrastructure/2026-12-21-phone-task-reset-experiment.yml`
   — full evidence: windows, verdicts, v38_decision_input.
2. Logs: `docs/ssot/jobs/infrastructure/2026-12-21-phone-task-exp{,2}{,-driver}.log`
   (4 files pulled from idc03:~/.local/state/).
3. `systemctl --user is-active phone-watchdog.{service,timer}` on idc03 →
   active/active; `tail ~/.local/state/phone-watchdog.log` → v3.7 daemon
   start 14:49:38, ssh fail->ok 14:49:45.
4. Live phone state ~14:50:30: TermuxActivity t2171 top (production
   residual recreated), mDreamingLockscreen=true, freeze=0.

spec_coverage:
  - item: "Stop timer+service only for short controlled window, restart via trap/finally; do not edit watchdog script"
    status: done
    note: "two windows 14:46:35-14:47:13 + 14:48:46-14:49:38 via phone-task-monitor.sh trap-restore; units inactive only inside; ~/.local/bin/phone-watchdog.sh never edited (v3.7 daemon start logged on each restore)"
  - item: "Recreate production residual once with exact NONFOCUS_THAW if needed; confirm TermuxActivity top"
    status: done
    note: "residual already present at both window opens (TermuxActivity t969 mFocusedApp+ResumedActivity, locked) — recreation not needed; exact deployed NONFOCUS_THAW embedded verbatim in driver and used for all pokes"
  - item: "am task focus <launcherTaskId> after FileReceiver poke; 15s sampling"
    status: done
    note: "window 1: poke 14:46:52 -> am task focus 2 14:46:54 -> 8 dense samples + monitor corroboration; topResumed->launcher t2 but mFocusedApp stayed Termux = PARTIAL/insufficient, documented"
  - item: "am stack remove <termuxTaskId> after poke if focus fails; ≤3 cycles"
    status: done
    note: "window 2: focus had failed -> poke -> am stack remove 969 at 14:49:07 -> SUCCESS cycle 1/3: termux task gone (post ids 0 0 2 1), launcher t2 resumed, keyguard intact, freeze/ssh clean"
  - item: "Success criteria / failure modes for v3.8 decision"
    status: done
    note: "stack-remove met success criteria (task gone + non-Termux top + keyguard held + no freeze/ssh failure); failure modes: task-focus partial, no keyguard bypass, no wrong-task removal, aux-pid freeze false-abort (harness, fixed v2) — full writeup in jobs yml v38_decision_input"

lessons:
  - "scp/sftp to idc03 lands files somewhere other than the login home (exit 0 but absent) — deploy scripts via `ssh idc03 'cat > ~/f' < local` instead."
  - "A blanket `cgroup.freeze=1` abort grep false-fires on benign aux-pid freezes (pid_13540/pid_30573) that occur even while unlocked+in use — scope freeze aborts to uid_10218 aggregate + the main pid (pid_5347), with ssh-fail x2 as backstop."
  - "`am task focus <taskId>` and `am stack remove <rootTaskId>` take DIFFERENT id spaces on MagicOS 9: focus wants the taskId (launcher=2), remove wants the rootTaskId (home root=1, termux root=969=taskId). Parse `am stack list` RootTask blocks correctly — root id is field $2."
  - "`am task focus` moves topResumedActivity but NOT mFocusedApp behind the secure keyguard; `am stack remove` clears both (mFocusedApp=null, resumed=launcher). For 'user unlocks off Termux' guarantees, measure BOTH fields."
  - "Task ids are dynamic: production pokes recreated the removed TermuxActivity as t2171 within ~60s of restore — always re-resolve via `am stack list` per cycle, never hardcode."
  - "Sibling phone-experiment dispatches DO serialize via board comms: a hold-request comment on the running sibling's card plus a ~4min watch window avoided a unit-stop collision this run."
