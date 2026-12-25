# Dispatch outcome — fleet-jobs-chronic-failure-triage

Card: `fleet-jobs-chronic-failure-triage` (SYS-0065)
Branch: `dispatch/20261218-132815-in-scripts-chaba-fleet-status-`
Commit: `4207419ee27` — feat(fleet-jobs): chronic-failure triage

## What changed

**`scripts/chaba/fleet-status.py`** — jobs section now age-classes every
failing job via new `job_age_class()`:
- `chronic` = `consec>=20` OR `first_seen` older than 7d — renders FIRST
  under a `!! chronic (N) — pinned job-chronic-<job>-<host> cards:`
  header, each line marked `!!`, worst-first (consec desc, then oldest
  first_seen), capped at 8 + overflow line.
- `new (<24h)` group (cap 4 + overflow).
- `aging (24h-7d or age n/a)` middle tier (cap 2 + overflow) — added
  because the spec's two named groups don't cover 1–7d failures;
  mislabeling them "new" would be dishonest. Unparseable/missing
  `first_seen` lands in aging (no benefit of the doubt).
- Collector now keeps the full `first_seen` ISO (was truncated to a
  date); each line shows `since <date> (<age>)`; `last_error` display
  capped at 60 chars to stay inside MAX_CHARS=3400.

**`scripts/ops/job-health-sweep.py`** — chronic pin-card lifecycle:
- `is_chronic()` (live verdict `consec>=20` OR state `first_seen`>7d),
  `chronic_card_id()` → `job-chronic-<job>-<host>` (board-id safe),
  `chronic_pin_card()` (create review/triage/high card → reopen if
  human-closed while still chronic → one refresh comment/day via
  `chronic_ping` stamp + request_id dedup), `chronic_unpin_card()`
  (auto-close on recovery / sub-chronic / manifest removal).
- State fields `chronic_card`/`chronic_ping` in
  `~/.local/state/job-health-sweep.json`; board errors leave flags set
  so the next hourly tick retries. Runs per-host → zero cross-host races.
- **Bug fix:** continuing failures only ran `sync_job_state` at flip
  time — `consec`/`last_error`/`updated` froze for whole episodes
  (verified live: `job-health-sweep@tony-dell` state `updated` stuck at
  2026-12-07). New freshen loop re-syncs every still-failing job each
  tick so the digest shows real streaks. `first_seen`/episode clock
  unchanged.

**Tests** — `tests/ops/test_fleet_status.py` (new, 10 tests:
classification boundaries + grouped render order/markers/caps);
`tests/ops/test_job_health_sweep.py` (+8 tests: pin create on
consec>=20 and on >7d age, same-day idempotence, no pin sub-chronic,
close-on-recovery, reopen-while-done, close-on-manifest-removal,
state freshen). 46 tests pass.

**Trail doc** —
`docs/ssot/jobs/monitoring/2026-12-18-fleet-jobs-chronic-failure-triage.yml`
(decision record, rejected alternatives, verify steps, findings).

## Verified

- `python3 -m unittest tests.ops.test_job_health_sweep
  tests.ops.test_fleet_status` → 46 tests OK.
- Live `fleet-status.py --check` from tony-macbook renders real data:
  `!! chronic (9)` — doc-mirror@con01 consec=32, chaba-system-report@con01
  (12d), timer-health-converge@tony-dell (11d), ansible-audit-board@idc02
  (10d), job-health-sweep@×5 (timer-no-next-elapse, 11–12d) — above
  `new (<24h) (15)` and `aging (29)` groups. Output 3434 chars, hits the
  3400 cap; tail truncation now clips only the lowest-signal nesttools
  line (jobs are highest-signal — correct priority).
- Pre-commit hooks passed (SSOT YAML validation + ssot-optimize gate).

## How it lands / verify next digest

- Merge to master → exec checkouts pick it up on next `chaba-repo-sync`
  (≤15min on idc03/dell, hourly elsewhere). No unit reinstall needed —
  same script paths.
- Next `chaba-fleet-status` run (daily 07:35 on tony_dell/tony_omen/
  idc03) renders the grouped jobs block.
- Each host's hourly `job-health-sweep` (at :23) creates
  `job-chronic-<job>-<host>` cards for its chronic offenders on first
  pass — expect ~9 cards (incl. 5 job-health-sweep self-pins, see
  finding below). Pins auto-close when jobs recover.

## Finding worth a follow-up card

`job-health-sweep` flags **itself** `timer-no-next-elapse` on all five
hosts since ~2026-12-07, yet the timer verifiably fires hourly (next
elapse populated, `last_run` fresh, `timer_problems()` returns `[]`
interactively AND under `systemd-run --user`). The flag only reproduces
inside the sweep service context — likely a `systemctl --user show`
probe-environment/load issue in `timer_problems` (empty props →
flagged). Not fixed here (scope). The new pins will surface it as
`job-chronic-job-health-sweep-<host>` cards — intended escalation —
but a dedicated look at the sweep service env / CTL_TIMEOUT under
8-worker journal load is warranted.

## Notes / deviations

- Spec said "two groups"; implemented three (added honest `aging`
  middle tier) — documented in code + trail doc.
- Auto-card implemented in `job-health-sweep.py` (the layer owning
  per-job state + board writes, hourly, race-free) rather than inside
  the 3-host render job — rejected alternatives recorded in trail doc.
- This is NOT a job card (no ssot.jobs.yml/systemd changes) — 'merged'
  is the done state; pin cards appear on hosts' next sweep ticks after
  repo-sync, no install step needed.

lessons:
- job-health-sweep only synced state on failure-transitions — continuing
  failures froze consec/last_error/updated for whole episodes; any
  consumer of job-health-sweep.json was reading flip-time snapshots.
- `systemctl --user show` probes can behave differently inside a
  systemd --user service vs an ssh/session context — a flag that only
  reproduces in-service needs a service-context repro (systemd-run
  --user) before trusting it.
- fleet-status.py --check from a laptop reaches all five sweep hosts
  over tailnet — good enough for live render verification without
  deploying.
