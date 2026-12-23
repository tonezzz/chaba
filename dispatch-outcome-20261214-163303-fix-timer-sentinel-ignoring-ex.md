# Dispatch outcome — timer-sentinel-expected-alert-exit-gap

Card: `timer-sentinel-expected-alert-exit-gap` (OPS-2335)
Branch: `dispatch/20261214-163303-fix-timer-sentinel-ignoring-ex`
Commit: `0e17c157c46` — fix(timer-sentinel): honor expected_alert_exit via shared alert_exit contract

## What was wrong

`ssot.jobs.yml` jobs declaring `expected_alert_exit: true` (retry-storm-watch
x6 hosts, nlm-queue-watch, aihub-devin-usage-freshness,
aihub-credit-usage-sweep) exit 1/2 BY CONTRACT on warn/crit — they file
their own board-api /inbox alert and print an `ALERT_EXIT_MARKERS` line.
job-health-sweep honored the contract, but the timer-timeline collector +
timer-sentinel pair only read `systemctl show -p Result`, so every
contractual exit-code re-opened/re-commented the `timer-alert-*` card on
every run (aihub-credit-usage-sweep reopened 4x in 9 days). Prior two
dispatch attempts died on provider rate-limit, not code — this run
implemented the fix fresh.

## What changed (8 files, +661/-53)

- **`scripts/lib/alert_exit.py` (new)** — single source for the contract:
  `ALERT_EXIT_MARKERS`, `alert_exit_ok(unit, events)` (newest-activation
  tail scan), `alert_exit_grep(unit)` (journalctl --grep ERE),
  `host_key()` (tony_dell→tony-dell), `expected_alert_exit_jobs(manifest)`.
- **`scripts/ops/job-health-sweep.py`** — marker list, journal grep, and
  `alert_exit_ok` now imported from the lib (re-exported; zero behavior
  change — all 26 existing sweep tests still pass).
- **`scripts/ada/timer-timeline-update.py`** — `collect_script()` appends
  an `@@ALERT@@` section: one `journalctl --user -u <id>.service --since
  -72h -o json --grep <contract>` per expected_alert_exit job on each
  collected host; `_parse_alert_events()` + `alert_exit_ok()` stamp
  `timers[<id>]["alert_exit']` into the sweep dict, ledger.jsonl, and
  state.json (via `_state_timer`, key only present when computed).
- **`scripts/ada/timer-sentinel.py`** — new `_timer_failing()` suppresses
  the failure finding when `alert_exit is True`; `_live_verify` returns
  False (no reopen) for a live exit-code with a contractual verdict but
  still reopens on disabled/masked; `_heal_reason` auto-closes open
  timer-alert cards on contractual exits (checked before the
  result==success gate, which a warn/crit run never meets since
  failed_now stays true until the next activation).
- **Tests** — `tests/ops/test_alert_exit.py` (new, lib + collector),
  `tests/ops/test_timer_sentinel_alert_exit.py` (new, _timer_failing +
  _live_verify), `test_timer_sentinel_heal.py` (+3 alert_exit cases).
- **Trail doc** — `docs/ssot/jobs/ops/2026-12-14-timer-sentinel-expected-alert-exit.yml`.

## Semantics (important)

`alert_exit=true` requires POSITIVE journal evidence — the newest
activation's tail after the last Starting/Started marker contains an
ALERT_EXIT_MARKER. Nonzero exit WITHOUT a marker → `alert_exit=false` →
still alerts (a crashed watcher must keep carding). Absent verdict (old
collector, undeclared job, journal fetch failure) → legacy behavior.
Deploy-order safe both ways (new sentinel + old collector = status quo;
new collector + old sentinel = verdicts recorded but unused).

Note: `nlm-queue-watch` and `check-aihub-devin-usage-freshness` declare
`expected_alert_exit` but emit NO markers and have NO other alert lane —
their nonzero exits still card, which is correct (exit code IS their
signal). Their manifest flag is effectively a no-op under the marker
contract; flagging for a possible follow-up cleanup.

## Verification

- `pytest tests/ops/test_alert_exit.py test_timer_sentinel_alert_exit.py
  test_timer_sentinel_heal.py test_job_health_sweep.py` → **64 passed**.
- Broader `tests/ops/` sweep: 499 passed, 1 pre-existing failure
  (`test_render_jobs` GeneratedTree drift — portfolio-morning-advice
  missing / set-factor-paper differs on BASE, unrelated to this change;
  verified by stashing). 2 collection errors from missing PIL (env).
- Live journalctl check on con01 confirmed `--user -u <unit>.service
  --grep <contract> -o json` returns the Starting/marker MESSAGEs the
  parser consumes.
- Sentinel `--dry-run` against synthetic state.json: exit-code +
  `alert_exit:true` → no finding; `alert_exit:false` and absent verdict
  → findings still fire.
- Collector `collect_host` end-to-end (mocked ssh output): verdict lands
  in timer dict and `_state_timer`.

## Deployment / done-condition

collector + sentinel co-locate on tony_omen and exec from the host's
chaba checkout — they pick this up via normal repo-sync after merge; no
unit/render changes needed. After the next 15-min collector tick writes
`alert_exit` into state.json, the sentinel stops firing
`timer-alert-*-aihub-credit-usage-sweep` / `retry-storm-watch` /
`nlm-queue-watch`-style contractual exits and auto-closes the open
aihub alert card via `_heal_reason`. Live verification of that requires
the merge + repo-sync — flagged here since dispatch close-out does not
deploy.

## Follow-ups (not done, noted)

- CMS rollup `classify()` intentionally unchanged — still shows raw
  Result/exit (truthful); the verdict is a watchdog-layer concept.
  Optional: surface alert_exit as a distinct rollup state if the 🔴
  noise bothers.
- `expected_alert_exit: true` on marker-less jobs (nlm-queue-watch,
  aihub-devin-usage-freshness) is dead config — either add markers+an
  alert lane or drop the flag.
- Pre-existing `test_render_jobs` generated-tree drift on master.

lessons:
- expected_alert_exit is a marker-gated contract, not a manifest flag:
  the job must print an ALERT_EXIT_MARKERS line on stdout during the
  newest activation or watchdogs still count the exit as failed.
- failed_now (list-units --state=failed) stays true for a oneshot until
  its NEXT activation — heal logic for contractual exits must run before
  any result==success/exit==0 gate or it can never heal.
- journalctl --grep patterns containing the unit name can't be shared
  across a shell loop — bake one journalctl per unit with its own
  --grep (unit ids are [a-z0-9_-], safe to embed unquoted).
- Dispatch worktree path typos are easy (`dispatch-wt-20261014` vs
  `20261214`) — a stray write landed in an old October worktree; mv'd
  back. Double-check absolute paths before write/create.
