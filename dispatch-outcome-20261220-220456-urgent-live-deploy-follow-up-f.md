# Dispatch outcome — phone-watchdog-v35-recovery-bypass-livefix-con01

URGENT live deploy follow-up for PR #392 commit `26470c9353a` ("phone-watchdog:
clear ssh recovery bypass before start-all"). Deployed the exact committed
script to idc03 and verified live. No repo commits/pushes needed or made.

## What was done

1. **Located the commit.** `26470c9353a` is the head of
   `origin/devin/1797766704-phone-watchdog-nonfocus-unfreeze` (PR #392 branch),
   not yet merged to master. Extracted
   `git show 26470c9353a:scripts/host/idc03/phone-watchdog.sh` (539 lines,
   23663 bytes, sha256 `e48b9d0b36323ab932a40f2c7cc4b928e01319da47eb071a753add96a65a4e69`).
2. **Confirmed deploy delta is exactly the fix.** Live `~/.local/bin/phone-watchdog.sh`
   on idc03 was sha256 `92de86e275e9…` = script at `26470c9353a^` byte-for-byte;
   diff vs new version is only the flag-clearing hunk (+7/-4).
3. **Backup + install.** `cp -p` →
   `~/.local/bin/phone-watchdog.sh.bak-v35pre-20261220-220626` on idc03, then
   scp'd the committed script over `~/.local/bin/phone-watchdog.sh`
   (mode 755 preserved).
4. **Restart.** `systemctl --user restart phone-watchdog.service` at
   2026-12-20 22:06:38 +07.

## Verification evidence (all on idc03, live)

- **Service active:** `systemctl --user is-active phone-watchdog.service` →
  `active`, running since 22:06:38, Main PID 3600952.
- **Daemon start line present:**
  `2026-12-20T22:06:38+07:00 v3.5 daemon start (tick=6s poke_sleep=5s ssh_every=60s probe_every=20s test_every=1800s test_secs=120s fg_after=120s inuse_gate=on)`
- **sha256 / bash -n:** remote `sha256sum` = `e48b9d0b…4e69` — identical to the
  committed source; remote `bash -n` clean.
- **Recovery-bypass fix exercised live:** the restart's first probe produced a
  real `ssh fail->ok` transition at 22:06:45; log shows
  `ssh fail->ok` → `ssh recovered - running start-all.sh on phone` — with the
  new code `SSHFAIL_FLAG`/`POKE_FG_FLAG` are `rm -f`'d *before*
  `ensure_url_opener`/`maybe_startall` can block the loop.
- **No Termux pokes while awake/unlocked + ssh=ok — LIVE-PROVEN:** at
  ~22:15–22:17 the phone was `mWakefulness=Awake` +
  `mDreamingLockscreen=false` (keyguard dismissed, active use) with
  `ssh=ok`. A 75s logcat capture shows the poke_daemon's gated adb shell
  command firing on cadence (`adbd service requested 'shell,v2,raw:A=$(dumpsys
  power …); L=$(dumpsys window …); if [ "$A" = Awake ] && [ "$L" = false ];
  then exit 0; fi; am start … TermuxFileReceiverActivity …'`) — the
  `INUSE_GATE` evaluated `exit 0`, so the `am start` never ran:
  **0 TermuxFileReceiverActivity launches, 0 TermuxActivity START/Displayed
  events** in the window (vs. the every-~5s receiver→TermuxActivity cycle
  observed while locked). `SSHFAIL_FLAG`/`POKE_FG_FLAG` were absent, so the
  gate was not bypassed.
- **Locked-state pokes still correct:** during the earlier 22:07–22:11 window
  (phone Awake + `mDreamingLockscreen=true`, ssh=ok) receiver pokes fired
  normally — v3.5 pokes locked/dozing/asleep states by design.
- **System left healthy:** immunity test ran 22:12:02→22:14:02
  (`test inconclusive (asleep=0 locked=1) - guard, retest in 10m`), back in
  guard mode, `NONFOCUS_FLAG` re-armed, service active.

## Rollback path

On idc03:

```sh
cp -p ~/.local/bin/phone-watchdog.sh.bak-v35pre-20261220-220626 ~/.local/bin/phone-watchdog.sh
systemctl --user restart phone-watchdog.service
```

(Older backups also present: `.bak-v34-20261220-210504`, `.bak-v32-20261220-202226`.)

## Notes

- Deployed artifact is byte-identical to `26470c9353a:scripts/host/idc03/phone-watchdog.sh`;
  PR #392 itself is still unmerged — repo copy on master does not yet carry
  this fix, so any future redeploy must come from the PR branch until merge.
- `mFocusedApp` was `com.termux/.app.TermuxActivity` behind the keyguard —
  the documented v3.5 residual (Termux left frontmost after sleep-cycle
  pokes); user may land on Termux once on unlock. Durable fix remains the
  Honor "App launch: manage manually" exemption per the script header.

spec_coverage:
  - item: "Deploy committed script to idc03 ~/.local/bin/phone-watchdog.sh with backup"
    status: done
    note: "scp'd git show 26470c9353a:scripts/host/idc03/phone-watchdog.sh; backup .bak-v35pre-20261220-220626"
  - item: "restart phone-watchdog.service"
    status: done
    note: "systemctl --user restart at 22:06:38 +07; active since"
  - item: "verify: service active"
    status: done
    note: "is-active=active, PID 3600952"
  - item: "verify: daemon start line present"
    status: done
    note: "v3.5 daemon start … inuse_gate=on logged 22:06:38"
  - item: "verify: no Termux pokes while phone awake/unlocked and ssh=ok"
    status: done
    note: "live 75s logcat window 22:15-22:17 with phone Awake+unlocked: INUSE_GATE exit 0, 0 receiver/TermuxActivity launches"
  - item: "verify: bash -n/sha256 matches deployed source"
    status: done
    note: "remote sha256 e48b9d0b…4e69 == committed blob; bash -n clean both sides"
  - item: "verify: rollback path stated"
    status: done
    note: "cp .bak-v35pre-20261220-220626 back + systemctl --user restart (above + card comms)"
  - item: "No commit or push needed"
    status: done
    note: "no repo changes made; deploy was file-copy over ssh"

lessons:
  - "phone-watchdog.sh deploys are file-copies to idc03:~/.local/bin/, not repo sync — always sha256 the live file against `git show <commit>:scripts/host/idc03/phone-watchdog.sh` before/after; live was byte-identical to the fix's parent commit this time."
  - "Restarting phone-watchdog.service always produces an instant ssh fail->ok transition (LAST_SSH inits to fail) — a free live exercise of the recovery path; watch ~/.local/state/phone-watchdog.log right after restart."
  - "Poke-flag absence is ambiguous: SSHFAIL/POKE_FG absent = good, but POKE_FLAG/NONFOCUS_FLAG are also legitimately absent during the 120s immunity test and when LOCKED=no — check the log for 'immunity test' before assuming a problem."
  - "dumpsys window 'mShowingDream=false mDreamingLockscreen=<x>' puts two booleans on one line — grep -o 'true|false' returns both; parse mDreamingLockscreen specifically or you will misread lock state."
  - "INUSE_GATE proof without user interaction: adbd logs the full gated shell command ('adbd service requested shell,v2,raw:…exit 0; fi; am start…') — counting TermuxFileReceiverActivity string hits overcounts; count actual ActivityTaskManager START/Displayed events instead."
