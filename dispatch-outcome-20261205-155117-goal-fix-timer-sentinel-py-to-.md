# Dispatch outcome — timer-sentinel-postreboot-false-heal

## What changed

Fixed the post-reboot false auto-close in the timer watchdog (OPS-1761).

- `scripts/ada/timer-timeline-update.py` — the per-host collector now also
  reads `ExecMainExitTimestampMonotonic` for each service, parses it into
  `timers[name].exit_mono` (microseconds since boot), and persists it into
  `state.json`. A nonzero value proves the service actually exited in the
  current boot.
- `scripts/ada/timer-sentinel.py` — `_heal_reason` now requires
  `exit_mono > 0` before treating `result=success` as healed. Two cases
  stay open:
  - post-reboot never-run oneshot reporting the per-boot default
    `Result=success` (`exit_mono == 0`, the observed "result=success at -"
    signature), and
  - `state.json` written by a pre-fix collector with no `exit_mono` key
    (unverifiable → stays open, per the existing "unverifiable stays open
    for a human" contract).
- `tests/ops/test_timer_sentinel_heal.py` — new unittest module, 6 cases
  covering post-reboot default, real this-boot success, missing field,
  still-failing, disabled timer, and unreachable host.
- `docs/ssot/jobs/ada/2026-12-05-timer-sentinel-postreboot-heal.yml` —
  incident-fix trail (root cause, fix, verification, residual race).

## Result

`python3 -m unittest tests.ops.test_timer_sentinel_heal` — 6/6 pass.
`py_compile` clean on both edited scripts.

## How to verify

- Unit: `python3 -m unittest tests.ops.test_timer_sentinel_heal -v`
- Live: after the next `timer-timeline-update` sweep writes `exit_mono`
  into `~/.local/share/chaba/timer-timeline/state.json`, run
  `scripts/ada/timer-sentinel.py --dry-run` on the sentinel host and
  confirm no `[auto-resolved]` close fires for a timer-alert card whose
  service has not exited since the host's last boot.

## Residual (documented, out of scope)

A failure landing between the 15-min sweep collect and the sentinel tick
can still see a stale `success` (the OPS-1150 14:15 close). Closing that
race needs a live `systemctl show` in `reconcile`, noted in the job doc.

## Deploy note

Both scripts ship via normal repo sync. Until the collector writes
`exit_mono`, heals conservatively stall (cards stay open) rather than
false-close — safe direction.

lessons:
- systemd `Result=success` is per-boot runtime state; never-run units
  report it after reboot — gate heal checks on
  `ExecMainExitTimestampMonotonic > 0`, not on `Result` alone.
- When a state file gains a new field, treat its absence as
  "unverifiable → don't act" during rollout; the sentinel's
  stay-open-for-a-human contract makes conservative stalls safe.
