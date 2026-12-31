# Dispatch outcome — fleet-dock-vitals-fresher-than-daily-hos-aee53d

Card: fleet dock vitals — fresher-than-daily host telemetry (follow-up to
board4-fleet-dock-add-per-host-vitals-co-390753).
Date: 2027-01-01 · Executor: devin @ tony-dell · Commit: e28c9d15cf9 on
`dispatch/25700101-023141-follow-up-to-board4-fleet-dock` (9 files, +197/-4).

## Decision: option 2 — higher-cadence producer (not runner-reported, not status quo)

Verified facts that drove the pick:

- `/apps/board-api` reverse-proxies to `https://idc03.taila0626a.ts.net:10000`
  from every web edge (`stacks/web/Caddyfile:64-73`), and `chaba-board-api`
  runs only on idc03 (`systemd/chaba-board-api.service` →
  `~/CascadeProjects/chaba-tony-dell`, the served checkout). So **only
  idc03's `~/.local/state/fleet-vitals.jsonl` feeds `/fleet-vitals`** — the
  dock column, `dispatch_iteration.py` pool gating, and merge-sweep's
  `_fleet_vitals_note()` all read that one file.
- tony_dell/tony_omen jsonl copies feed only their own daily memory render
  (disk forecast / mddb growth) — daily cadence is fine there.
- Option 1 (runner `/ready` vitals) would touch `runner-agent.py`
  fleet-wide (manifest pin bump + `_self_update` propagation, unverifiable
  end-to-end in-session) and still misses non-runner hosts in
  `VITALS_HOSTS` (michael-ha, kk-mac). Option 2 covers all 9 probed hosts
  uniformly through the existing ssh probe.

## What changed

- `scripts/chaba/fleet-status.py` — new `--vitals-only` flag →
  `vitals_only()`: `collect_vitals()` + `collect_mddb()` +
  `record_vitals_snapshot()` only. No render, no other collectors, and
  deliberately **no `update_heartbeat` pulse** — that stamp is the
  dead-renderer detector; a fresh pulse from a lane that skips the render
  would mask a dead daily `chaba-fleet-status`. Exit 1 only when zero
  hosts answered (same blind-producer rule as the full render).
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `chaba-fleet-vitals`
  on idc03, `on_calendar: '*-*-* *:21/30:00'` (fires :21/:51, jittered
  ≤5min → worst-case snapshot age ~36min), `persistent`, `timeout: 5m`,
  `emit_run`, execs the flag from the idc03 exec checkout
  (`~/CascadeProjects/chaba`, 15-min repo-sync). Note documents why
  idc03-only and the heartbeat exclusion.
- `systemd/generated/idc03/chaba-fleet-vitals.{service,timer}` — rendered
  units committed (render-jobs --ids chaba-fleet-vitals).
- `docs/ssot/generated/jobs.idc03.yml` — catalog regenerated
  (render-jobs-catalog.py; jobs-render-drift gate).
- `scripts/board/board-api.py` — `fleet_vitals_view()` now self-tunes
  `stale_after_s` from observed snapshot cadence: `_vitals_cadence_s()`
  takes the median interval of the last ≤40 jsonl timestamps; effective
  stale window = `min(26h, max(1h, 3×cadence))`. Daily producer → 26h
  (unchanged); 30-min lane → ~1.5h so a dead freshness lane dims instead
  of silently coasting as fresh. No transition cliff — it tightens only
  after ~20 high-cadence lines accumulate.
- `scripts/render-board2.py` — two comments updated (~daily → ~30min);
  the JS already reads `fv.stale_after_s`/`fv.stale` so no behavior change.
- Tests: `tests/board/test_board_api_fleet_vitals.py` (+3 cadence cases:
  30-min→5400s/dims at 2h, daily→93600s cap, 5-min→3600s floor) and
  `tests/ops/test_fleet_status.py` (+2 vitals_only mock tests).

## Verified

- Live: `python3 scripts/chaba/fleet-status.py --vitals-only` on tony-dell →
  "8/9 hosts reachable" in ~22s, appended a real snapshot line to
  `~/.local/state/fleet-vitals.jsonl` (kk-mac/michael-ha-class host
  unreachable is fail-soft data, same as daily).
- `fleet_vitals_view()` against the real jsonl: `stale_after_s=93600`,
  `cadence_s≈86392` — daily behavior unchanged until hourly lines land.
- `pytest tests/board/test_board_api_fleet_vitals.py
  tests/ops/test_fleet_status.py tests/test_fleet_status_mddb_growth.py`
  → 35 passed. `tests/ops/test_render_jobs.py + test_jobs_render_drift.py`
  → 56 passed.
- `render-jobs.py --host idc03 --check` → OK 623 jobs, 7 hosts.
- `jobs-render-drift.py --repo-only` → 7 ok, 0 fail (after catalog regen).
- `ssot-validate-all.mjs` → 12013 files, 0 errors.
- `unit-map-drift.py --base HEAD` → 0 fail; `systemd-analyze calendar
  '*-*-* *:21/30:00'` valid; compileall clean.
- Pre-commit gate passed (pytest budget note is informational; targeted
  suites run manually above).

## Activation path (post-merge, no manual install)

1. Merge lands on origin/master → idc03 `chaba-repo-sync` (15-min) pulls
   `--vitals-only` into the exec checkout.
2. `jobs-units-converge` auto-apply copies + enables
   `chaba-fleet-vitals.timer` from the committed
   `systemd/generated/idc03/` units on its next check cycle.
3. First fire appends 30-min snapshots → `/fleet-vitals` `age_s` stays
   <~40min → dock column fresh; `stale_after_s` self-tightens to ~1.5h.

Ordering caveat: if the timer activates before repo-sync lands the flag,
each fire exits argparse-2 once and self-heals next tick (noted in the
job note). kanban-act's `service_active:chaba-fleet-vitals.timer@idc03`
evidence check is the correct gate — hold in review until the timer is
live and has fired once.

## How to verify after activation

- `systemctl --user list-timers chaba-fleet-vitals.timer` on idc03 → next
  elapse ≤30min out.
- `tail -3 ~/.local/state/fleet-vitals.jsonl` on idc03 → `at` stamps ≤30min
  apart.
- `curl -s https://idc03.taila0626a.ts.net:10000/fleet-vitals | jq
  '{age_s, stale_after_s, stale}'` → `age_s` < ~2400, `stale_after_s` ≈5400-7200.
- Fleet dock vitals column undimmed with real values.

spec_coverage:
  - item: "pick one of the three freshen options"
    status: done
    note: "option 2 chosen — rationale in 'Decision' above; idc03-only
      scope verified via Caddyfile proxy + single board-api host"
  - item: "Done when: vitals column reflects telemetry <1h old during
    fleet activity, OR documented decision daily is sufficient"
    status: partial
    note: "code complete + locally verified; live <1h freshness lands
      automatically post-merge via jobs-units-converge + repo-sync —
      cannot be literally true until the timer fires on idc03"
  - item: "job-card install evidence (render-jobs + install)"
    status: partial
    note: "units rendered + committed (systemd/generated/idc03/
      chaba-fleet-vitals.{service,timer}); activation is automatic via
      jobs-units-converge post-merge — service_active evidence pending"

lessons:
  - "/apps/board-api always proxies to idc03:10000 — only the board-api
    host's ~/.local/state/fleet-vitals.jsonl feeds /fleet-vitals; check
    the Caddyfile before assuming per-render-host copies matter."
  - "jobs-units-converge auto-apply copies AND activates committed
    systemd/generated units post-merge — no manual render-jobs --install
    needed for new ssot.jobs.yml entries (daily check cycle)."
  - "fleet-status.py --vitals-only must NOT call update_heartbeat: the
    per-writer pulse is the dead-renderer detector; a side lane pulsing
    would mask a dead daily render."
  - "board-api.py changes self-deploy: kanban-commit.sh try-restarts
    chaba-board-api.service when scripts/board/*.py lands in a pull."
  - "Adding a job to ssot.jobs.yml requires regenerating
    docs/ssot/generated/jobs.<host>.yml via render-jobs-catalog.py or
    jobs-render-drift --repo-only fails (CI gate)."
