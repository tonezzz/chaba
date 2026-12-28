# Dispatch outcome — phone-watchdog-foreground-broadcast-experiment

**Result: verified-NEGATIVE for v3.8 broadcast keepalive — with a real mechanism finding.**
Controlled window ran clean on chaba-phone (HONOR NAA-LX2) 2026-12-21 11:48:55→11:51:28 +07;
production phone-watchdog v3.7 stopped/restored via script trap only, verified healthy after.

## What was tested

Card asked whether `FLAG_RECEIVER_FOREGROUND` broadcast delivery to
`com.termux/.app.TermuxOpenReceiver` unfreezes uid 10218 enough to run `onReceive`,
potentially replacing FileReceiver pokes in watchdog v3.8.

## Key findings (full detail: docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-fg-broadcast-experiment.yml)

1. **Spec'd component is undeliverable.** `TermuxOpenReceiver` is `exported=false` with
   no intent-filter; shell broadcasts are SKIPPED at enqueue ("Permission Denial … not
   exported from uid 10218", never dispatched). `am` prints `Broadcast completed: result=0`
   anyway — prior "accepted from shell" evidence was am-level acceptance masking denial.
   `--receiver-foreground` IS supported on this build but cannot bypass export policy.
2. **Only reachable uid-10218 receiver** is `com.termux.api/androidx.profileinstaller.
   ProfileInstallReceiver` (exported, perm=DUMP held by shell) — verified DELIVERED —
   but it runs in cgroup `uid_10218/pid_15295`, NOT `pid_5347` where sshd/python/phoneapp live.
3. **Mechanism confirmed anyway:** every broadcast → `HnFreezerController: unfreeze
   pid=15295` ~15 ms post-enqueue → process executes queued code (SensorReaderService logs
   +1–13 ms later) → `freeze ref=1` ~1.0 s later. 35 cycles in the 150 s window. Non-fg
   sensor broadcasts trigger identical unfreezes — generic delivery behavior, not fg-specific.
4. **Node cgroup untouched:** pid_5347 stayed freeze=0 all window (TermuxActivity frontmost
   exempts it); broadcasts cannot reach it regardless — no receiver exists in its cgroup.
5. **Broadcasts are anti-keepalive semantically:** each notify drives PG_ash doze→hibernation
   then naps the package.

**Verdict for v3.8: reject.** Two independent walls — spec'd receiver undeliverable, and the
only deliverable receiver sits in the wrong process cgroup with only ~1 s transient unfreeze.
FileReceiver activity poke remains the only verified invisible thaw.

## Safety

Zero aborts; ssh ok 8/8, phoneapp 200 8/8; no UI surfaces; service+timer restored 11:51:28,
v3.7 daemon start logged, ssh fail→ok 11:51:36, 4+ min clean production observation after.

## Artifacts (all in docs/ssot/jobs/infrastructure/)

- `2026-12-21-phone-fg-broadcast-exp.sh` — experiment driver (deployed copy, idc03 ~/)
- `2026-12-21-phone-watchdog-fg-broadcast-experiment.log` — 116-line window log
- `2026-12-21-phone-watchdog-fg-broadcast-experiment-logcat.txt` — 635-line evidence extract
  (full 1.5 MB logcat remains at idc03:~/.local/state/phone-fg-broadcast-exp-logcat.txt)
- `2026-12-21-phone-watchdog-fg-broadcast-experiment.yml` — findings/runbook report

spec_coverage:
  - item: "Baseline: wakefulness, mDreamingLockscreen, focused/top activity, uid_10218 cgroup.freeze, ssh :8022, phoneapp :8000/status.json"
    status: done
    note: PRE/BASELINE_SAMPLE lines 11:48:54-55; ssh ok, phoneapp 200
  - item: "Wait up to 20 min for natural locked/asleep; do NOT force sleep"
    status: done
    note: polled 11:34→11:48:45, qualified on mDreamingLockscreen=true (Awake+locked), no forced sleep
  - item: "Stop phone-watchdog.timer+service for controlled window; restart via trap/finally; do not edit watchdog script"
    status: done
    note: stopped 11:48:55-56, trap RESTORE 11:51:28, both units active, v3.7 daemon start logged
  - item: "Send foreground-priority broadcast every ~5s for 120-180s; no FileReceiver pokes"
    status: done
    note: 29 iters ~5.2s over 153s, broadcast-only; spec'd TermuxOpenReceiver sent at start+end, loop target pivoted to ProfileInstallReceiver (documented — spec'd component proven enqueue-denied pre-window)
  - item: "Sample every 5-10s freeze/wakefulness/keyguard/focus + ssh/phoneapp ~20-30s; capture logcat"
    status: done
    note: 29 samples ~6s, 8 ssh/phoneapp probes, 1.5MB logcat captured + 635-line extract committed
  - item: "Abort early on freeze=1 x3 or ssh fail x2; restore production immediately"
    status: done
    note: abort logic implemented (node-critical cgroup + ssh streaks); never triggered — ssh ok 8/8
  - item: "Record exact command support/errors"
    status: done
    note: --receiver-foreground supported (am usage + flg=0x10400010); TermuxOpenReceiver Permission Denial recorded; ProfileInstallReceiver DELIVERED
  - item: "Success criteria eval for v3.8: broadcast-only keeps freeze absent/transient + ssh/phoneapp reachable + zero UI + onReceive executes"
    status: done
    note: negative — see yml interpretation_for_v38; onReceive-path execution proven for receiver's own process only
  - item: "Comm with exact timestamps, command variants, transcript evidence"
    status: done
    note: card comms posted at claim/progress/final; this doc + yml + log + logcat extract

lessons:
  - `am broadcast` rc=0 + "Broadcast completed" does NOT mean delivery — non-exported receivers are SKIPPED at enqueue; always confirm via `dumpsys activity broadcasts` (disp=1970 = never dispatched).
  - com.termux/.app.TermuxOpenReceiver is exported=false with no intent-filter on Termux 0.118.3 — unreachable from shell in ANY freeze state; prior "delivers from shell" notes were wrong.
  - com.termux.api shares uid 10218 (sharedUserId) but runs in its own cgroup pid_* — per-process freezer means broadcasts to it can never thaw the pid_5347 cgroup hosting sshd/services.
  - Honor HnFreezerController unfreezes a broadcast's target process ~15ms post-enqueue for ~1s then refreezes — broadcast delivery is a momentary thaw, not a keepalive; PG_ash also dozes/naps the package per bc_notify.
  - pid_5347 escapes CachedFreezer whenever TermuxActivity is frontmost (even behind keyguard/asleep) — freeze only engages when Termux is STOPped; experiment windows inherit whatever frontmost state production pokes left.
