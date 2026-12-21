# Dispatch outcome — phone-watchdog-cyclic-launcher-reset-experiment

Card: phone-watchdog-cyclic-launcher-reset-experiment (OPS-2917 / DEV-2917)
Date: 2026-12-21, host con01, phone chaba-phone (HONOR NAA-LX2, 100.92.65.6)

## Result: VERIFIED-POSITIVE for the cyclic v3.8 candidate

Ran the stress test live: **44 cycles** of `KEYCODE_WAKEUP + NONFOCUS_THAW
(exact v3.7 line 229) -> sleep ~2s -> generic launcher HOME reset` over
**~211s** (180s phase clean + 28s of the optional extension) at ~4.8s
cadence, all behind the engaged secure keyguard, until Tony's natural
unlock tripped the spec'd keyguard-bypass abort at 14:22:42 +07.

- **Focus:** 79 samples — launcher/launcher 41, termux/termux 33,
  termux-focused/launcher-resumed 5 (mid-transition). Each poke holds a
  com.termux activity in mFocusedApp for ~2s; the trailing HOME reset
  restores UniHomeLauncher as steady state.
- **Keyguard:** mDreamingLockscreen=true in 78/79 samples; the only
  false is the unlock sample itself. Never dismissed/bypassed.
- **Node-critical freeze:** uid_10218 root + pid_5347 cgroup.freeze=0 in
  ALL 79 samples — never froze. Aux pid_10271 froze transiently (max 2
  consecutive) — non-aborting per spec.
- **Health:** ssh :8022 16/16 ok, phoneapp :8000 200 on all 16 probes.
  Zero outages.
- **Unlock landing:** at Tony's unlock, mFocusedApp AND
  topResumedActivity = UniHomeLauncher t2 — the trailing reset meant he
  landed on the launcher, not Termux.

Watchdog v3.7 restored by trap at 14:22:44; v3.7 daemon start 14:22:45,
ssh recovered 14:22:52; service+timer active and clean >6min post-restore
incl. Tony's active use. `~/.local/bin/phone-watchdog.sh` md5
`7b0d43e6…` identical before/after — production untouched.

One honest wrinkle: the first driver launch (14:08) no-op'd in <1s due
to a bash `set -u` bug (`local a=$1 b=$((... + a))` expands all args
before assigning → unbound var killed the command-substitution
subshell). Watchdog downtime from that was ~3s, trap-restored. Fixed,
redeployed, rerun — the 14:19 window above is the valid run. Documented
in the yml `driver_bug:` section.

## Files

- `docs/ssot/jobs/infrastructure/2026-12-21-phone-cyclic-launcher-exp.sh` — experiment driver (also idc03 `~/phone-cyclic-launcher-exp.sh`)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-cyclic-launcher-reset-experiment.log` — raw log (199 lines, from idc03 `~/.local/state/phone-cyclic-launcher-exp.log`)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-cyclic-launcher-reset-experiment.yml` — full evidence doc

## How to verify

1. Log: `PHASE1_DONE cycles=38 abort=0` 14:22:14; `ABORT keyguard
   dismissed/bypassed` 14:22:42; `RESTORE` 14:22:44; 79 `SAMPLE#` lines.
2. On idc03: `systemctl --user is-active phone-watchdog.service
   phone-watchdog.timer` → active/active; `tail
   ~/.local/state/phone-watchdog.log` → `v3.7 daemon start` 14:22:45.
3. Card comms on phone-watchdog-cyclic-launcher-reset-experiment.

spec_coverage:
  - item: "Baseline wakefulness/keyguard/top/focus, all uid_10218 cgroup.freeze paths, ssh :8022, phoneapp :8000"
    status: done
    note: "BASELINE_SAMPLE + BASELINE_SSH in log 14:19:11-12; freeze=0, ssh ok, phoneapp 200; session-start baseline also taken ~14:06"
  - item: "Wait up to 25min for natural locked/asleep; no force sleep while in use"
    status: done
    note: "driver WAIT_PHASE polled 14:08-14:19 +07; phone Awake+unlocked ~14:05-14:16 (Tony active), locked naturally; zero pokes from us while unlocked"
  - item: "Stop phone-watchdog.timer and service only for a controlled window and restart both via trap/finally"
    status: done
    note: "stopped 14:19:11 both confirmed inactive; trap restored 14:22:44; script md5 7b0d43e6 unchanged; earlier ~3s no-op window from driver bug also trap-restored"
  - item: "180s loop ~5s cadence: KEYCODE_WAKEUP + exact NONFOCUS_THAW + ~2s + launcher HOME reset; sample 2-5s; ssh/phoneapp 10-15s"
    status: done
    note: "44 cycles ~4.8s cadence; 79 samples ~2.5-3.5s; 16 ssh/phoneapp probes ~13s; NONFOCUS_THAW byte-identical to deployed v3.7 line 229"
  - item: "If 180s completes cleanly, optionally extend to 300s"
    status: done
    note: "PHASE1 180s clean (38 cycles); extension ran 28s/6 cycles until spec'd keyguard-bypass abort at Tony's unlock — total ~211s clean"
  - item: "Abort on keyguard dismissed/bypassed, node-critical pid_5347/cgroup.freeze=1 x3, or ssh fail x2; restore immediately"
    status: done
    note: "keyguard abort fired correctly at 14:22:42 (<2s to restore); zero critical freezes and zero ssh fails occurred so those gates never triggered"
  - item: "Success criteria: launcher/non-Termux dominates top/focus, keyguard engaged, node-critical unfrozen or transient-only, no ssh/phoneapp failure"
    status: done
    note: "ACHIEVED — launcher steady-state with bounded ~2s termux blips per cycle; keyguard engaged throughout; pid_5347/uid root never froze; ssh 16/16, phoneapp 200"
  - item: "Restart service+timer, observe 90s production operation"
    status: done
    note: "v3.7 daemon start 14:22:45, ssh fail->ok 14:22:52; verified active+healthy >6min post-restore incl. Tony's active use"
  - item: "End with comm 'no-op:' if no repo commit; otherwise commit driver/log/yml/outcome"
    status: done
    note: "driver+log+yml+outcome committed in this worktree; final comms posted"

lessons:
  - "bash `set -u` + `local a=$1 b=$(( $(date +%s) + a ))` = 'unbound variable' death: ALL local args expand BEFORE any assignment — never reference an earlier same-statement local inside a later arg's expansion; split declarations."
  - "Command-substitution `$(func)` swallows a set -u death silently (empty result, rc masked) — when a driver 'succeeds' suspiciously fast, suspect the subshell died; stderr was /dev/null'd at launch so nothing showed."
  - "On this build the FileReceiver poke transiently puts com.termux/.filepicker.TermuxFileReceiverActivity ITSELF in mFocusedApp (not just TermuxActivity) for ~2s — the trailing HOME reset still restores UniHomeLauncher as steady state every cycle."
  - "mDreamingLockscreen=false + mWakefulness=Awake is a reliable 'user unlocked/in-use' abort signal even mid-experiment; it fired correctly on Tony's natural unlock and the trap restored production in <2s."
  - "pgrep -f '<pattern>' inside an ssh 'bash -c' matches the wrapper itself — use pgrep -af and eyeball, or the check false-positives RUNNING after exit."
