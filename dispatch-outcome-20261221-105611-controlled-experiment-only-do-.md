# Dispatch outcome — phone-watchdog-home-reset-experiment

Controlled live experiment on chaba-phone (HONOR NAA-LX2, 100.92.65.6)
via idc03 adb + phone ssh, 2026-12-21 11:04:52→11:08:00 +07 window.

## Result: NEGATIVE — KEYCODE_HOME does not dislodge TermuxActivity

Tested sequence per spec: `KEYCODE_WAKEUP; <exact deployed v3.7
NONFOCUS_THAW>; sleep 2; KEYCODE_HOME` every ~7.2s for 180s (24
iterations) while phone-watchdog.service+.timer were stopped, phone
locked behind keyguard (mDreamingLockscreen=true 29/29 samples).

- topResumedActivity = `com.termux/.app.TermuxActivity` in 28/29 samples
  (the 1 exception was the transient FileReceiverActivity mid-poke);
  mFocusedApp agreed (27/29, same transient exception). ZERO non-Termux
  readings. TermuxActivity was already frontmost at baseline (residual
  from production pokes) and HOME never moved it.
- Safety clean: no sustained freeze — 9 isolated single-sample
  pid_26096 freeze=1 flickers during Asleep dips, all self-recovered;
  ssh ok 7/7, phoneapp 200 every probe; no aborts.
- Production restored: trap restarted service+timer at 11:08:00, v3.7
  daemon active 11:08:01, verified healthy through 60s+ observation
  (freeze recovered 0, ssh ok, phoneapp 200).

**Verdict for v3.8:** the per-poke home-reset candidate fails its success
criterion. Most likely mechanism: the secure keyguard consumes
KEYCODE_HOME before it reaches the activity stack. Cheaper alternative
worth considering instead: a single trailing HOME when pokes stop /
on unlock-transition — but that needs its own experiment since this one
can't isolate HOME's effect from poke re-raise.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-home-reset-experiment.yml` — full findings/runbook
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-home-reset-experiment.log` — raw 67-line timestamped transcript
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-home-exp.sh` — exact experiment driver (deployed to idc03:~/phone-home-exp.sh)
- `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v37-deployed.sh` — archived deployed v3.7 for reference
- Task-dir copies: `$TASK_DIR/logs/phone-home-exp-20261221-110452.log`, plus `phone-home-exp.sh`, `phone-watchdog-v37-deployed.sh`, `poll-phone-state.sh`, `logs/wait-state.log`

## spec_coverage

    spec_coverage:
      - item: "Read-only baseline: wakefulness, mDreamingLockscreen, focused/top activity, uid_10218 cgroup.freeze, ssh :8022, phoneapp :8000/status.json"
        status: done
        note: "baseline 10:57-11:04 +07 all captured (Awake+unlocked, freeze=0, ssh ok, phoneapp 200)"
      - item: "Safety gate: wait up to 20min for natural locked/asleep; do not force sleep"
        status: done
        note: "polled 10:59-11:01:48; proceeded only after mDreamingLockscreen=true at 11:01:48"
      - item: "Temporarily stop phone-watchdog.service for controlled window; record stop/start times; replace protection with experimental poke loop"
        status: done
        note: "timer+service stopped 11:04:57-58 (timer stopped too — OnUnitActiveSec backstop would restart service mid-window); restored 11:08:00 via trap"
      - item: "180s loop: exact deployed NONFOCUS_THAW + KEYCODE_WAKEUP, sleep 2, KEYCODE_HOME in same device shell, ~5s cadence"
        status: done
        note: "24 iterations 11:05:01-11:08:00, ~7.2s period, NONFOCUS_THAW byte-identical to deployed v3.7"
      - item: "Sample every 5-10s: all uid_10218 cgroup.freeze, mWakefulness, mDreamingLockscreen, mFocusedApp/top activity; ssh every ~20-30s"
        status: done
        note: "29 samples ~7s cadence + 7 ssh/phoneapp probes ~26s; raw log committed"
      - item: "Restart phone-watchdog.service before exit even on errors (trap/finally); confirm active + v3.7 log; observe 60s"
        status: done
        note: "trap restored at 11:08:00; is-active=active both units; v3.7 daemon start 11:08:01; 3 obs over ~60s all healthy"
      - item: "Keep timestamped log artifact under dispatch task dir + post evidence comms"
        status: done
        note: "logs/phone-home-exp-20261221-110452.log in TASK_DIR + committed copy in jobs dir; card comms posted"
      - item: "Do not change production watchdog script or install packages"
        status: done
        note: "zero edits to ~/.local/bin/phone-watchdog.sh; only unit stop/start + one experiment script in idc03 ~/"
      - item: "Success/failure criteria evaluation for v3.8 decision"
        status: done
        note: "FAILURE on frontmost criterion (0/29 non-Termux samples); safety criteria all passed — see job yml interpretation_for_v38"

## lessons:

- KEYCODE_HOME injected via `input keyevent` while the secure keyguard is up does NOT change topResumedActivity/mFocusedApp — likely consumed by keyguard; don't propose per-poke HOME for v3.8 without a discriminating single-HOME-after-pokes-stop test.
- phone-watchdog.timer (OnUnitActiveSec=3min) will resurrect a stopped phone-watchdog.service mid-experiment — stop BOTH units for any controlled window, restart service first then timer.
- adb one-liner freeze checks over ssh need the phone-side shell fragment single-quoted inside a remote `bash -s` heredoc; embedding `$(cat $f)` in a double-quoted ssh arg gets pre-expanded on idc03 and silently yields empty freeze values.
- Transient single-pid cgroup.freeze=1 flickers on pid_26096 during Asleep dips between ~7s pokes are NORMAL (self-recover next poke) — "sustained freeze" abort should require consecutive samples, not any single =1.
- Sampling topResumedActivity via `dumpsys activity activities | grep ResumedActivity` + `dumpsys window mFocusedApp` agree on this build; both showed TermuxActivity residual frontmost — consistent with the known mFocusedApp-residual pitfall.
