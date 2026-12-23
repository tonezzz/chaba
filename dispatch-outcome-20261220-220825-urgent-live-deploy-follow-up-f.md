# Dispatch outcome — phone-watchdog-v35-recovery-bypass-livefix-con01 (attempt 2)

## What happened

Host-only live deployment on idc03 — no repo commit/push (per card spec).
The previous attempt (devin-task-20261220-220456, swept as zero-commit at
22:06) had already performed the deploy but died before verification/evidence.
This run verified the deployed state end-to-end and confirmed the fix live.

## Deployed state (verified 2026-12-20 ~22:09–22:16 +07)

- Live script: `tony@idc03:~/.local/bin/phone-watchdog.sh`
  - sha256 `e48b9d0b36323ab932a40f2c7cc4b928e01319da47eb071a753add96a65a4e69`
    — byte-identical to `scripts/host/idc03/phone-watchdog.sh` @ commit
    `26470c9353a` (head of `devin/1797766704-phone-watchdog-nonfocus-unfreeze`,
    PR #392). `bash -n` clean on both copies. 23663 bytes, mtime 22:06.
- Backup: `~/.local/bin/phone-watchdog.sh.bak-v35pre-20261220-220626`
  (v3.4-pre image, 23471 bytes, written 22:06:26 immediately before deploy).
- Service: `phone-watchdog.service` active since 22:06:38 +07,
  `Result=success`, `ExecStart=%h/.local/bin/phone-watchdog.sh`,
  `Restart=always`. Timer remains as 3-min backstop (start on active unit is a no-op).
- Daemon start line present in `~/.local/state/phone-watchdog.log`:
  `2026-12-20T22:06:38 v3.5 daemon start (tick=6s poke_sleep=5s ssh_every=60s
  probe_every=20s test_every=1800s test_secs=120s fg_after=120s inuse_gate=on)`
- Recovery path exercised live: `22:06:45 ssh fail->ok (mode=guard)` →
  `22:06:47 ssh recovered - running start-all.sh on phone`. In v3.5 the
  `rm -f "$POKE_FG_FLAG" "$SSHFAIL_FLAG"` now runs BEFORE
  `ensure_url_opener`/`maybe_startall` (the ~55s worst-case ssh-block window),
  so the poke_daemon in-use gate is re-armed immediately on recovery instead
  of after start-all returns.

## No-poke verification (the actual bug surface)

- On-device gate probe at 22:15 while phone `mWakefulness=Awake` +
  `mDreamingLockscreen=false` (unlocked) + ssh=ok → `GATE=skip-pokes`.
- Phone unlocked ~22:12:26 (focus NotificationShade → TermuxActivity, the
  documented once-per-sleep-cycle residual). Immunity test ran 22:12:02–22:14:02
  (pokes fully paused), guard resumed 22:14:02.
- `adb logcat` since 22:12:00: **zero** `TermuxFileReceiverActivity` /
  `FileShareReceiverActivity` launches — every poke_daemon adb request carries
  the `INUSE_GATE` prefix (`A=…; L=…; if [ "$A" = Awake ] && [ "$L" = false ];
  then exit 0`) and exits before `am start`. Only adbd request lines appear;
  no activity-start/focus-churn events while unlocked.
- Flag files `.phone-watchdog-ssh-fail` and `.phone-watchdog-poke-fg` absent
  in `~/.local/state/` — bypass/escalation flags cleared and staying cleared
  while `LAST_SSH=ok` (heartbeat 22:11:45 `ssh=ok`; no fail transitions since).

## Rollback path

```
ssh tony@idc03
cp ~/.local/bin/phone-watchdog.sh.bak-v35pre-20261220-220626 ~/.local/bin/phone-watchdog.sh
systemctl --user restart phone-watchdog.service
grep 'v3.4\|v3.5 daemon start' ~/.local/state/phone-watchdog.log | tail -1
```

(Older backups also present: `.bak-v34-20261220-210504`, `.bak-v32-20261220-202226`.)

## How to verify

```
ssh tony@idc03 'sha256sum ~/.local/bin/phone-watchdog.sh; \
  systemctl --user is-active phone-watchdog.service; \
  tail -5 ~/.local/state/phone-watchdog.log'
# expect sha256 e48b9d0b…, active, last line a heartbeat/test line after
# the 22:06:38 "v3.5 daemon start" entry.
```

## spec_coverage

- item: "Deploy committed script (PR #392 commit 26470c9353a) to idc03 ~/.local/bin/phone-watchdog.sh with backup"
  status: done
  note: sha256 e48b9d0b… matches committed source byte-for-byte; backup .bak-v35pre-20261220-220626 present (deploy performed by prior attempt at 22:06, verified this run)
- item: "restart phone-watchdog.service"
  status: done
  note: service active since 22:06:38 +07, Result=success, current PID running the v3.5 script
- item: "verify: service active"
  status: done
  note: systemctl --user is-active = active; ExecStart=%h/.local/bin/phone-watchdog.sh
- item: "verify: daemon start line present"
  status: done
  note: 'v3.5 daemon start (… inuse_gate=on)' logged 22:06:38 in phone-watchdog.log
- item: "verify: no Termux pokes while phone awake/unlocked and ssh=ok"
  status: done
  note: on-device gate=skip-pokes at Awake+unlocked+ssh=ok; zero receiver-activity launches in logcat 22:12–22:16 across the 22:14:02 guard resume; bypass flags absent
- item: "verify: bash -n / sha256 matches deployed source"
  status: done
  note: bash -n clean on live + repo copies; sha256 identical to git show 26470c9353a output
- item: "verify: rollback path stated"
  status: done
  note: backup-copy + systemctl --user restart rollback documented above and in card comms
- item: "No commit or push needed"
  status: done
  note: zero repo commits made; host-only deploy per card spec

lessons:
- A swept zero-commit dispatch can still have completed a host-side deploy — always sha256-compare the live file against the committed source before re-deploying; this run found the work already landed and only verification was missing.
- `adb logcat | grep <activity>` on the phone counts adbd `service requested` lines that embed the full shell command (including the activity name) — filter out `adbd service requested` or you will false-positive on gated pokes that never launched anything.
- The phone's `mDreamingLockscreen` flips false on unlock while `mFocusedApp` can still read TermuxActivity (residual frontmost task) — verify pokes via actual activity-launch events, not the focused-app field alone.
- Immunity test windows (TEST_SECS=120) pause ALL pokes regardless of lock state — account for test-mode intervals when attributing poke silence to the in-use gate.
