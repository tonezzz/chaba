# Dispatch outcome — chaba-phone-store-forward-spec-gap (attempt 3)

## Result: Termux-port item closed (commits rescued); airplane VERIFY still blocked — phone physically dark ~5h

Attempt 2 (mn01, 2026-12-24) did the real work but died to the airplane-mode
lockout before merging; its 3 commits sat unpushed on a local branch. This
dispatch rescued them, re-verified device state, staged everything for the
moment the phone returns, and raised a board request for the physical wake.

## What changed (this worktree)

Cherry-picked attempt-2's stranded commits onto
`dispatch/25691225-020523-remainder-of-chaba-phone-store`:

- `9b5b5642d8e` docs(kb): nest-outbox applied on-device + airplane-mode adb
  recipe — MagicOS 9 truth: `cmd connectivity airplane-mode enable|disable`
  is the only working toggle; settings-put flag + AIRPLANE_MODE broadcast
  are no-ops; arm `setsid` self-restore BEFORE enabling.
- `b22db2e51eb` chore(phone): canonical copy of deployed
  `scripts/host/chaba-phone/nest-agent.py` — the on-device file now routes
  heartbeat → `enqueue("job-heartbeat","/job",coalesce=True)` and
  phone-cmd results → `enqueue("phone-cmd-result","/comment")` through
  `nest_outbox.Outbox`, exposes `outbox.stats()` in `status_blob()`.
  (On-device backup: `~/nest-agent.py.bak-20261224`.)
- `0a35bd3e59e` docs(jobs): attempt-2 trail yml (2026-12-24).
- New: `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-store-forward-spec-gap.yml`
  — attempt-3 trail + phone-return runbook.

## Device state (verified 2026-12-25 ~02:10 +07)

- tailnet UP (tailscale ping direct via LAN 192.168.2.79) — radios/WiFi fine,
  airplane mode is OFF (Tony's physical toggle ~20:33 worked; ssh recovered
  20:33→21:26 then died again).
- ALL user-space dead: ssh :8022 timeout (fail_age ~4.8h), no adb endpoint
  (`ep=none` since 20:10 — wireless debugging doesn't survive reboot),
  zero open TCP ports on .78/.79, app heartbeat stale ~6.2h on pre-outbox
  build 0.9.70+77bd33f. Signature = post-reboot FBE-lock: needs one physical
  unlock; wireless-debugging toggle if adb doesn't self-return.
- phone-watchdog v3.12 on idc03 active but adb-blind — all poke paths need
  an adb endpoint; outage already alerted.
- Verify APK staged: tony-omen `~/chaba-phone-verify-wt` @ `d75d9a9`
  (outbox cherry-pick onto app-update-survival tip), `app-debug.apk` 12MB.

## Board state

- Request raised: "chaba-phone is dark … please physically unlock … then
  re-queue" — options: awake+requeue (suggested) / descope-close / hold.
- If re-queued after wake, the runbook in the jobs trail yml has the exact
  steps; first check `~/outbox.jsonl` — the heartbeat queued during the
  real ~1h airplane outage should have flushed = bonus spool-survival
  evidence.

spec_coverage:
  - item: "ALSO evaluate porting to nest-agent.py (Termux side) — same JSONL-spool pattern is ~30 lines; prevents heartbeat gaps when only Termux is alive"
    status: done
    note: "Applied on-device 2026-12-24 by attempt 2: ~/nest_outbox.py + patched ~/nest-agent.py live, svc.sh respawn, enqueue->spool->ordered flush observed in nest-agent.log, req idempotency stamps verified on card comms. Canonical copy rescued into repo this dispatch (scripts/host/chaba-phone/nest-agent.py); backup ~/nest-agent.py.bak-20261224 on device."
  - item: "VERIFY: enable airplane mode, trigger phone-cmd status + location, disable airplane mode -> queued items flush in order; kill app mid-queue -> nothing lost"
    status: partial
    note: "Termux side: real ~1h airplane outage queued a heartbeat in ~/outbox.jsonl (flush observation pending phone return; normal-path flush already verified live pre-outage). App side: verify APK built (d75d9a9 on tony-omen) never installed — phone dark since ~21:26 +07, needs physical unlock. Blocker + runbook documented; board request raised for Tony."

lessons:
  - "dispatch worktree commits on a non-origin remote host (mn01 local branch) are invisible to merge-sweep — always check sibling dispatch worktrees for stranded work before declaring an item untouched"
  - "MagicOS airplane-mode: `cmd connectivity airplane-mode enable` works but kills adb+ssh instantly — arm a setsid self-restore in /data/local/tmp BEFORE enabling; settings-put restore is a silent no-op that leaves the phone dark for hours"
  - "post-airplane-mode phone death signature: tailnet ping OK + all TCP ports closed + ssh timeout = rebooted into FBE-lock; wireless debugging never auto-returns — only physical unlock revives it, watchdog adb-pokes can't help with ep=none"
  - "cherry-pick rescue works cleanly across dispatch branches: git fetch <host>:<path> <branch> then cherry-pick — no merge needed for docs+single-file commits"
