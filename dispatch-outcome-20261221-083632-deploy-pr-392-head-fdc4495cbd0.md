# Dispatch outcome — phone-watchdog-v37-guard-only-deploy (OPS-2902)

Host-only operational deploy of PR #392 head `fdc4495cbd02c8d55ed1a56ed3bac752a8675065`
(v3.7 guard-only correction) to the live idc03 phone watchdog. No repo commit/push per spec.

## What was done

1. Fetched `origin` in the dispatch worktree to materialize commit `fdc4495cbd0`
   (not present in the worktree's initial object store). Extracted
   `scripts/host/idc03/phone-watchdog.sh` from that commit; blob sha256 =
   `80f20a6c0175e45deefc2300ed9e02bc04cdaa3e57b9fe22ec276f6467d41c36`
   (prefix `80f20a6c0175e45d` — matches spec).
2. Pre-flight on idc03 confirmed the live file was still v3.6
   (sha256 `64232309e055d08e…`, log line `v3.6 daemon start … exempt_check=on`)
   and that immunity tests were still firing on schedule
   (`immunity test: receiver pokes paused for 120s` at 08:11, 08:23, 08:35 +07,
   all `test inconclusive`) — the exact false-positive churn v3.7 removes.
   The user unit `~/.config/systemd/user/phone-watchdog.service` has no
   `Environment=` overrides, so `PHONE_WATCHDOG_IMMUNITY_TEST` defaults to off.
3. Backup: `~/.local/bin/phone-watchdog.sh.bak-v36-20261221-083729`
   (sha256 `64232309e055d08eb0d29a7235a943ae1a1de5c8cff0773833caf57e80343189`).
4. Installed via scp → `.new` staging → `bash -n` OK → `mv` into place.
   Live sha256 now `80f20a6c0175e45deefc2300ed9e02bc04cdaa3e57b9fe22ec276f6467d41c36`
   — byte-identical to the committed blob.
5. `systemctl --user restart phone-watchdog.service` at 08:37:43 +07; service `active`.

## Verification evidence

- `bash -n` on the installed file: OK.
- Live sha256 == committed blob sha256 (above).
- Service: `systemctl --user is-active phone-watchdog.service` → `active`
  (Main PID bash, `Restart=always`, `TriggeredBy: phone-watchdog.timer` backstop).
- Startup log line (exact):
  `2026-12-21T08:37:43+07:00 v3.7 daemon start (tick=6s poke_sleep=5s ssh_every=60s probe_every=20s test_every=1800s test_secs=120s fg_after=120s inuse_gate=on probe_default=off immunity_test=off)`
  — contains `probe_default=off immunity_test=off` as required.
- No automatic immunity test: waited past the initial 300 s window
  (NEXT_TEST ≈ 08:42:43 +07). Log through 08:42:47 shows only
  `heartbeat tick=50 mode=guard locked=no ssh=ok` — zero `immunity test` /
  `mode=test` / `IMMUNE` lines after the v3.7 start. Script logic confirms
  this is structural, not timing: `MODE=guard` at init; the guard→test
  transition is gated on `[ "$IMMUNITY_TEST" = on ]` (line ~487) and probe
  mode is only reachable via test mode, so with `immunity_test=off` the
  daemon can never leave guard. `PHONE_WATCHDOG_IMMUNITY_TEST` remains an
  explicit experiment opt-in.
- Reachability (from idc03, the watchdog's own vantage):
  - `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6` → OK.
  - `curl http://100.92.65.6:8000/status.json` → HTTP 200, live JSON
    (`dev: honor-naa-lx2`, batt 38% CHARGING, wifi TONY-IP).
- No sleep/wake or foregrounding was forced; the restart's own wake sequence
  (`adb up via 100.92.65.6:5555`) and normal ssh-fail→ok recovery
  (`start-all.sh` on phone) ran unaided.

## Rollback path

```
ssh idc03 'cp -a ~/.local/bin/phone-watchdog.sh.bak-v36-20261221-083729 ~/.local/bin/phone-watchdog.sh && systemctl --user restart phone-watchdog.service'
```

## spec_coverage

- item: "Install exactly scripts/host/idc03/phone-watchdog.sh from commit fdc4495cbd02c8d55ed1a56ed3bac752a8675065 to idc03 ~/.local/bin/phone-watchdog.sh. Expected sha256 prefix 80f20a6c0175e45d."
  status: done
  note: live sha256 80f20a6c0175e45deefc2300ed9e02bc04cdaa3e57b9fe22ec276f6467d41c36 == committed blob.
- item: "First make a fresh timestamped backup of the currently deployed file. Restart phone-watchdog.service (user unit)."
  status: done
  note: backup ~/.local/bin/phone-watchdog.sh.bak-v36-20261221-083729 (sha 64232309…); service restarted 08:37:43 +07, active.
- item: "Verify bash -n, live sha256 matches the committed blob, service active, and log line `v3.7 daemon start` includes `probe_default=off immunity_test=off`."
  status: done
  note: all four checks pass; startup log line quoted above.
- item: "Verify no automatic immunity test starts after the initial 300s window would have fired; inspect script logic and log startup mode. Verify ssh and phoneapp http://100.92.65.6:8000/status.json remain reachable. Do not force sleep/wake or foreground anything."
  status: done
  note: observed >300 s post-start, mode stayed guard; transition is code-gated on IMMUNITY_TEST=on; ssh :8022 OK; status.json HTTP 200; nothing forced.
- item: "Rollback path if needed: restore the fresh backup and restart the same user service."
  status: done
  note: backup in place; restore command recorded above (not needed — deploy healthy).
- item: "Host-only operational work: no repo commit/push. After verification post a comm line beginning exactly `no-op: host-only idc03 v3.7 deployment completed;` plus evidence so zero-commit closeout does not retry."
  status: done
  note: zero commits in worktree; no-op comm line posted to card with evidence.

## Lessons

- The dispatch worktree's object store may lack the PR head commit even after
  the branch was pushed — `git fetch origin` first, then `git show <sha>:<path>`.
- v3.6→v3.7 live check that matters: grep the running log for
  `immunity test: receiver pokes paused` — if those lines recur after deploy,
  the env gate regressed; `immunity_test=off` in the `v3.7 daemon start` line
  is the fast proof.
- The phone-watchdog user unit carries no `Environment=` — env-gated
  experiments like `PHONE_WATCHDOG_IMMUNITY_TEST=on` require a unit drop-in
  or manual run; default-off is therefore the real production posture.
