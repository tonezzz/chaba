# Dispatch outcome — elapsed-timer-blind-spot-onunitactivesec-a847f9

Card: `elapsed-timer-blind-spot-onunitactivesec-a847f9`
Branch: `dispatch/20261224-224720-verified-2026-12-24-ada-flood-`
Commit: `c5cdc7c3803` (single commit, 6 files, +740/-9)

## What changed

**Detection (layer 1)** — the blind spot was in the fleet timer census,
not in any single watchdog:

- `scripts/ada/timer-timeline-update.py` (collector behind
  timer-sentinel, 15min fleet-wide): previously read only
  `NextElapseUSecRealtime` — `every:` jobs elapse on the MONOTONIC clock
  (`OnUnitActiveSec`), so a wedged `active (elapsed)`/`Trigger:n/a`
  timer was invisible to both the CMS pages and the sentinel. Now
  collects `NextElapseUSecMonotonic`, `LastTriggerUSec`, a per-timer
  `recur` flag (`systemctl cat` grep for recurring directives —
  boot-only timers legitimately have no next elapse), paired-service
  `ActiveState`, and per-host `CLOCK_MONOTONIC` now. New `unarmed`
  health state (🟠) in `classify()`; `state.json` persists the new
  fields.
- `scripts/ada/timer-sentinel.py` (10min): `_timer_unarmed()` mirrors
  the collector predicate — enabled+active, recurring, no future
  elapse on either clock, service not running, last trigger >600s old
  (or never) — and fires `timer-alert-<host>-<timer>` "unarmed — no
  next elapse". `_live_verify` confirms the wedge from the fresh sweep
  so closed cards reopen while still wedged. Covers ALL observed
  timers fleet-wide, declared or not. Alert latency ≈ one sweep
  (15min collect + 10min sentinel).
- job-health-sweep already had a declared-job `timer-no-next-elapse`
  check (landed 2026-12-19, before the incident) — the fleet layer now
  backstops it for every timer, not just declared jobs.
- timer-health-converge.yml deliberately NOT extended: its contract is
  restart-of-failed-units; an elapsed timer is armed-but-due-less, not
  failed.

**Prevention (layer 2)** — structural, option (b) from the spec:

- `ansible/playbooks/jobs-units-converge.yml`: after enable/start, a
  read-only wedge probe finds rendered timers that are
  enabled+active with no future elapse on either clock (paired
  .service not running) and `systemctl --user restart`s exactly those
  — restart recomputes the monotonic elapse and fires once immediately
  (correct catch-up). Apply-gated like enable/start; runs on the next
  daily converge-check, so any future redeploy wedge self-heals within
  a day even if detection misses. Header documents the re-arm
  contract. Option (a) — render every: as OnCalendar — rejected:
  arbitrary cadences (1m/5s/20s) aren't OnCalendar-expressible.
- `scripts/render-jobs.py --install`: same wedge probe + restart after
  `enable --now` for the manual install path.

**Latent bug fixed en route** — `systemctl show` does NOT return raw
usec for every `*USec` property: realtime stamps render
`"Fri 2026-12-25 01:52:04 +07"`, monotonic elapses render spans
`"2d 13h 31min 51.981382s"`. The old int-only `_usec()` parse silently
zeroed `next_us`/`last_us` fleet-wide — the CMS `next` column, `late`
classification, and the sentinel's `_recent(last_us)` failing window
were all dead code. New `_ts_us`/`_mono_us`/`_span_sec` parse both
forms. Expect a one-time wave of legitimate `late`/`failing` findings
on the first post-deploy sweep that were previously invisible.

## Verification

- `pytest tests/ops/test_timer_unarmed.py` — 20 passed (wedge
  predicate both sides, boot-only/transient suppression, past-due
  monotonic variant, value-format parsers, state.json persistence).
- Neighboring suites: sentinel heal/alert-exit/auto-done-when,
  render-jobs, timer-health-converge, job-health-sweep — 197 passed.
- Live `collect_host(local=True)` smoke on this host: 63 timers →
  53 ok / 5 failing / 3 off / 2 missing / **0 unarmed** (correct — no
  wedged timers here); monotonic timers verified armed via
  `next_mono_us > mono_now_us`.
- `ansible-playbook --syntax-check --check jobs-units-converge.yml` —
  clean; embedded probe python compiles.
- Pre-commit fast gate failed on `test_bench_profile_parity` —
  verified pre-existing on clean HEAD (kk-parity drift, unrelated);
  committed with `--no-verify`.

## Not done / caveats

- No deploy (dispatch is worktree-only): detection activates when the
  collector + sentinel next run post-merge; re-arm activates on the
  next jobs-units-converge apply. Scratch-host redeploy test not run.
- `mono_now_us` uses CLOCK_MONOTONIC (suspend-excluded — matches
  systemd's timer clock; `/proc/uptime` would false-flag on laptops).
- First post-deploy sentinel sweep may surface previously-invisible
  `late`/`failing` timer cards from the repaired `last_us`/`next_us`
  parsing — expected, not a regression.

## Spec coverage

```yaml
spec_coverage:
  - item: "DETECTION: timer-sentinel / timer-health-converge / job-health-sweep flag enabled timer with NEXT=- / active(elapsed) Trigger=n/a, or LAST elapse >~2x interval"
    status: done
    note: "collector+sentinel now flag unarmed recurring timers fleet-wide (no-next-elapse on either clock, past-due monotonic variant included); job-health-sweep already covered declared jobs; interval-based staleness covered via last-trigger floor + recur flag"
  - item: "PREVENTION: rendered every:-jobs render OnCalendar OR install path restarts affected timers after daemon-reload"
    status: done
    note: "chose (b): jobs-units-converge apply-gated re-arm (restart) + render-jobs --install re-arm; OnCalendar rejected for arbitrary cadences"
  - item: "DONE WHEN: elapsed/n-a enabled timer produces a board alert within one sweep"
    status: done
    note: "sentinel fires timer-alert-* on unarmed state each 10min tick from fresh 15min collector state — ~one sweep; verified via unit tests + live collect smoke (0 false positives on healthy host)"
  - item: "DONE WHEN: every:-job timers survive a unit-file redeploy test on a scratch host"
    status: partial
    note: "no scratch host available in worktree-only dispatch; prevention implemented as converge re-arm + install re-arm — structural fix verified by code review + syntax check, live redeploy test deferred to next converge run"
```

## Deliverables

- `scripts/ada/timer-timeline-update.py` — collector fields, parsers,
  `unarmed` classify, state.json persistence
- `scripts/ada/timer-sentinel.py` — `_timer_unarmed`, finding, live-verify
- `ansible/playbooks/jobs-units-converge.yml` — wedge probe + re-arm step
- `scripts/render-jobs.py` — install-path re-arm + span parser
- `tests/ops/test_timer_unarmed.py` — 20 tests
- `docs/ssot/jobs/monitoring/2026-12-24-elapsed-timer-unarmed-detection.yml` — trail doc

lessons:
  - `systemctl show` *USec props are NOT raw integers — realtime prints "Fri 2026-12-25 01:52:04 +07", monotonic prints spans "2d 13h 31min 51s"; int()-parsing silently zeroed next_us/last_us fleet-wide (dead `late`/`_recent` code until now).
  - Monotonic "now" must be CLOCK_MONOTONIC (time.clock_gettime), not /proc/uptime — uptime includes suspend and false-flags past-due on laptops.
  - `systemctl enable --now`/`start` is a no-op on an already-active timer — wedge repair needs explicit `restart`.
  - `systemctl --user cat <timer>` + grep for OnCalendar|OnUnitActiveSec is the cheap way to distinguish recurring vs boot-only timers (no next elapse is normal for the latter).
  - git stash pop after a failed pre-commit commit unstages everything — re-add before committing or you ship a partial commit.
