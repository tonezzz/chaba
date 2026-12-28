# Dispatch outcome — phone-watchdog-explicit-launcher-reset-experiment-spec-gap

Card: phone-watchdog-explicit-launcher-reset-experiment-spec-gap (remainder of OPS-2914 / phone-watchdog-explicit-launcher-reset-experiment)
Date: 2026-12-21, host mn01 driving idc03, phone chaba-phone (HONOR NAA-LX2, 100.92.65.6)

## Result: DONE — full >=15s single-shot isolation window completed, VERIFIED-POSITIVE

The one uncovered spec item is now covered. Window 14:16:21→14:16:40 +07
(~19s, 11 samples ~1.5-2s apart): FileReceiver poke → +2s → ONE generic
HOME launcher start → sampled continuously, zero further pokes.
UniHomeLauncher stayed mFocusedApp+topResumedActivity in every sample
through Awake→Asleep; mDreamingLockscreen=true throughout (secure
keyguard engaged, never bypassed); uid_10218 parent + node-critical
pid_5347 freeze=0; only non-critical pid_10271 CachedFreezer-froze
(expected, logged); ssh ok + phoneapp 200 every probe. No aborts.
Watchdog v3.7 restored via trap 14:16:41 (~26s downtime), verified
active/v3.7-log/ssh-ok/phoneapp-200 post-restore.

One earlier attempt (14:05) hit a 3-second Asleep→unlocked race — the
waiter saw a transient lock and the phone was picked up/unlocked before
the window; the script's sample abort fired correctly and motivated two
new guards (post-stop recheck + pre-launch recheck). See evidence doc.

## Files

- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-launcher-single-shot-experiment.yml` — evidence doc
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-launcher-single-shot-experiment.log` — raw log (from idc03 `~/.local/state/phone-launcher-exp-ss.log`)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-launcher-exp-single-shot.sh` — remainder driver (deployed idc03 `~/phone-launcher-exp-single-shot.sh`)

## How to verify

1. Log: `C1_SAMPLE#1-#11` (14:16:21-14:16:38) all show
   `mFocusedApp`/`topResumedActivity` = UniHomeLauncher t2 +
   `mDreamingLockscreen=true`; `C1_NOTE` lines show only pid_10271
   freeze=1; `LOOP_DONE success=1 abort=0`; `RESTORE` 14:16:41.
2. On idc03: `systemctl --user is-active phone-watchdog.service
   phone-watchdog.timer` → active/active; watchdog log shows
   `v3.7 daemon start` 14:16:41.
3. Card comms on phone-watchdog-explicit-launcher-reset-experiment-spec-gap.

spec_coverage:
  - item: "Single-shot isolation: poke → ~2s → one launcher start → sample 1-2s ≥15s; ssh/phoneapp ~10-15s; no pokes during window"
    status: done
    note: "Attempt B 14:16:21-14:16:40 +07: 11 samples over ~19s post-launch, all UniHomeLauncher top/focused + keyguard engaged, ssh/phoneapp probes ok, zero pokes in window — see yml window_b/result_b"

lessons:
  - "mDreamingLockscreen=true can appear for a single poll during Asleep→pickup — require 2 consecutive locked readings (~20s apart) before firing an experiment, and re-check lock state immediately before `am start` (3s unlock race observed live)."
  - "The spec's 'freeze=1 x3' abort is ambiguous per-pid: non-critical aux termux pids freezing after pokes stop is the EXPECTED CachedFreezer condition — scope aborts to node-critical pids (uid_10218 parent / pid_5347) plus ssh double-fail, and log all freeze observations."
  - "Generic HOME `am start` behind the lockscreen now confirmed stable for a full ~19s window (11 samples) — v3.8 trailing-reset primitive is solid; remaining unknown is still persistence AT the unlock moment."
