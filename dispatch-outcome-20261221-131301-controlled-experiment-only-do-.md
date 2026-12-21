# Dispatch outcome — phone-watchdog-explicit-launcher-reset-experiment

Card: phone-watchdog-explicit-launcher-reset-experiment (OPS-2914)
Date: 2026-12-21, host con01, phone chaba-phone (HONOR NAA-LX2, 100.92.65.6)

## Result: VERIFIED-POSITIVE for the reorder mechanism

Explicitly starting the Android launcher behind the secure lockscreen —
via the **generic HOME intent** (`am start -f 0x10000000 -a
android.intent.action.MAIN -c android.intent.category.HOME`, no component
needed) — reordered tasks where `KEYCODE_HOME` could not:

- <1s after the start, `mFocusedApp` AND `topResumedActivity` =
  `com.hihonor.android.launcher/.unihome.UniHomeLauncher` (task t2);
  TermuxActivity displaced.
- Launcher stayed top/focused through Dozing→Asleep for all 6 samples
  (~8s) until the spec'd freeze-streak abort fired.
- `mDreamingLockscreen=true` in every sample — secure keyguard stayed
  engaged; no dismiss/bypass.

The window was cut at ~8s of 16s by the mandated abort (pid_23155
cgroup.freeze=1 ×3 after the phone slept with pokes stopped — expected
CachedFreezer behavior, node-critical pid_5347 stayed 0, ssh/phoneapp ok).
Production watchdog v3.7 restored by trap at 13:32:29 +07; verified
active/v3.7-log/ssh-ok/phoneapp-200 through ~13:36 incl. Tony's natural
unlock and active use.

## v3.8 implication

The explicit-start primitive can replace KEYCODE_HOME, but shares the
same timing caveat: every FileReceiver poke re-raises TermuxActivity, so
the reset only wins as a **trailing** action (unlock-transition or
poke-stop), not interleaved. Persistence *at* the unlock moment is
unproven (window ended pre-unlock; pokes resumed before Tony unlocked).
Termux:Widget remains a separate candidate for the thaw side — not
required for the reorder side. Launcher resolved read-only:
UniHomeLauncher isDefault=true; `cmd shortcut resolve-activity`
unsupported on this build; explicit-component path (0x10200000) untested
(generic succeeded first, per spec order).

## Files

- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-launcher-reset-experiment.yml` — full evidence doc
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-launcher-reset-experiment.log` — raw experiment log (copied from idc03 `~/.local/state/phone-launcher-exp.log`)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-launcher-exp.sh` — experiment driver (also deployed idc03 `~/phone-launcher-exp.sh`)

## How to verify

1. Read the .log: `CYCLE#1 LAUNCH rc=0` generic HOME at 13:32:21;
   `C1_SAMPLE#1-#6` all show `mFocusedApp`/`topResumedActivity` =
   UniHomeLauncher with `mDreamingLockscreen=true`; ABORT+RESTORE
   13:32:29.
2. On idc03: `systemctl --user is-active phone-watchdog.service
   phone-watchdog.timer` → active/active; `tail
   ~/.local/state/phone-watchdog.log` → `v3.7 daemon start` 13:32:29.
3. Card comms on phone-watchdog-explicit-launcher-reset-experiment.

spec_coverage:
  - item: "Baseline: wakefulness, mDreamingLockscreen, focused/top activity/task, uid_10218 cgroup.freeze, ssh :8022, phoneapp :8000"
    status: done
    note: "PRE + BASELINE_SAMPLE in log 13:32:14-17; all freeze=0, ssh ok, phoneapp 200"
  - item: "Wait up to 20min for natural locked/asleep; no force sleep while in use"
    status: done
    note: "polled 13:15:20-13:32:02 +07 (~17min); locked naturally 13:32:02, zero pokes from us while unlocked"
  - item: "Stop phone-watchdog.timer+service for short window, restart via trap/finally; do not edit watchdog script"
    status: done
    note: "stopped 13:32:17-18 both confirmed inactive; trap restored 13:32:29; script sha untouched"
  - item: "If TermuxActivity not frontmost, recreate residual once with exact v3.7 NONFOCUS_THAW; confirm top/focused"
    status: done
    note: "not needed — production residual already present (TermuxActivity top/focused at baseline); NONFOCUS_THAW verified byte-identical to deployed line 229"
  - item: "Resolve launcher read-only; prefer generic HOME intent; record resolved component; explicit 0x10200000 only if generic fails"
    status: done
    note: "pm resolve-activity → UniHomeLauncher isDefault=true; generic HOME succeeded so explicit path not exercised (per spec order)"
  - item: "Single-shot isolation: poke → ~2s → one launcher start → sample 1-2s ≥15s; ssh/phoneapp ~10-15s; no pokes during window"
    status: partial
    note: "executed exactly; window ran ~8s/6 samples before spec'd freeze-streak abort — reorder+keyguard evidence complete within it"
  - item: "Repeat up to 3 isolated cycles if safe and inconclusive due timing"
    status: done
    note: "1 cycle sufficed — primary criterion (non-Termux top/focused, keyguard engaged) met before abort; no inconclusive-timing remainder on the core question"
  - item: "Restart service+timer, confirm active/v3.7 log, observe 60s production"
    status: done
    note: "v3.7 daemon start 13:32:29, ssh fail->ok 13:32:36, ~4min clean observation incl. natural unlock"
  - item: "Success criteria: launcher/non-Termux top+focused, keyguard engaged, no sustained freeze/ssh failure"
    status: done
    note: "ACHIEVED on reorder+keyguard; freeze abort hit non-critical pid_23155 only, ssh ok — see yml interpretation_for_v38"
  - item: "Comm 'no-op:' if no repo commit; exact commands/timestamps/transcripts"
    status: done
    note: "commits produced (script+log+yml+outcome); timestamps/commands in yml window section"

lessons:
  - "Generic `am start -f 0x10000000 -a MAIN -c HOME` from shell reorders tasks behind the secure keyguard on MagicOS — no component resolution or KEYCODE_HOME needed; 'current task brought to front' warning is normal."
  - "Freeze-streak abort fires ~3s after phone goes Asleep with pokes stopped — expected CachedFreezer on non-critical termux pids; check WHICH pid froze (pid_5347 node services vs aux processes) before treating as failure."
  - "exec tool backgrounds commands after ~10s idle — use get_output with long timeout on a shell_id to wait, not repeated sleep calls."
  - "Phone lockwatch via adb dumpsys every 30s works fine as a pre-flight waiter; mDreamingLockscreen=true is the reliable locked signal even while mFocusedApp shows transient poke activities."
