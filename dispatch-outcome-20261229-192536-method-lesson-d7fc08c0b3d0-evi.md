# Dispatch outcome — restart-cadence-evidence-2026-12 (OPS-3039)

Card: `docs/ssot/kanban/cards/restart-cadence-evidence-2026-12.yml`
Date: 2026-12-29 · Worktree: dispatch-wt-20261229-192536-method-lesson-d7fc08c0b3d0-evi
Commit: `c86212b5129` on `dispatch/20261229-192536-method-lesson-d7fc08c0b3d0-evi` (not pushed)

## What this dispatch did

The card's evidence (measured 2026-12-22) had already been partially
actioned in batches 1–3 (2026-12-22/23 comms): mddb-memory-sampler
wired, mddb-ops restart cadence 24h→6h (pre-registered experiment,
review 2026-12-30), and the first round of TimeoutStartSec raises.
This dispatch applied the remaining recommendations:

- **D2 — memory-threshold guard (new):** `scripts/mddb/memory-guard.py`
  + `mddb-memory-guard` job on idc03 (every 10min, emitted run).
  Restarts `mddb`, `mddb-ops`, or `mddb-cms` only after
  `memory.current > 90% of memory.high` for 3 consecutive samples
  (~30min sustained), then health-gates :11023/:11026/:11027 for 120s.
  Gates mirror ops-daily-restart.sh / cms-wedge-watchdog.py:
  mddb-backup active/activating/reloading skips everything; activating/
  reloading units deferred; mddb-ops skipped during the compaction
  maintenance flag (<6h) or standalone prune/drain; 2 restarts/service/
  24h budget. `GUARD_DRY_RUN=1` supported; state at
  `~/var/chaba/state/mddb-memory-guard.json`. mddb-panel deliberately
  excluded (live panel is the idc02 node dashboard; no idc03 health
  port declared).
- **D3 — remaining cap raises** in `docs/ssot/infrastructure/ssot.jobs.yml`
  for jobs still at their TimeoutStartSec cap (evidence 2026-12-22,
  caps unchanged since):
  - devnest-capacity-broker 5m→10m (worst: 1637 kills / 3881 runs, 42%)
  - devnest-report-feed 3m→6m (376/1331)
  - network-scan-tony 120s→5m (80/1331)
  - bank-inspect 15m→30m (5/14)
  - chaba-kanban-brief 5m→10m (108/606)
  - ansible-converge-check 90m→2h (4/15, kills at exactly 3600s)
  - set-universe-sweep 3h→4h (hit cap once; resumable weekly job)
  - devin-dispatch-watch tony_omen + mn01: added explicit `timeout: 10m`
    (was inheriting the 5m renderer default; p95 235s/max 302s)
- Regenerated `systemd/generated/` units for tony_dell, idc03,
  tony_omen, mn01 + `docs/ssot/generated/jobs.idc03.yml` catalog;
  updated the MIGRATED timeout pin for network-scan-tony in
  `tests/ops/test_render_jobs.py`.

## Deliberately not changed

- **kanban-sync, chaba-cached-videos, chaba-starboard-tracker** — D4
  says fix the full-reprocessing, not the cap. Their timer-alert /
  chronic-failure cards are already `done`; caps left at 10m/15m/15m.
- **mddb-backup** — 4h cap kept; the rc=1 failures are a separate bug
  already carded (`timer-alert-idc03-mddb-backup`, backlog, now
  tracking a disk-headroom skip on the cms leg).
- **ada-pi-orch-bench** — the hand-installed unit is the deployed
  source of truth (note in ssot.jobs.yml: renderer can't express its
  ExecStartPre/ExecStartPost hooks); an ssot timeout edit would not
  reach the live unit.
- **media-inbox-update-kk/tony, gdrive-backup** — spec says keep/watch;
  already recovered/fine.

## Verification

- `python3 -m py_compile scripts/mddb/memory-guard.py` — OK;
  `GUARD_DRY_RUN=1` run exits 0 (no mddb cgroups on this host).
- `python3 -c "import yaml; yaml.safe_load(...)"` on ssot.jobs.yml — OK.
- `python3 scripts/render-jobs.py --host <h>` for all four affected
  hosts; `jobs-render-drift.py --repo-only` → `7 ok, 0 warn, 0 fail`.
- `pytest tests/ops/test_render_jobs.py test_jobs_render_drift.py
  test_render_jobs_catalog.py test_unit_map_drift.py` → 63 passed;
  `test_job_health_sweep.py test_timer_sentinel_auto_done_when.py` →
  53 passed.
- Pre-commit fast gate + SSOT validation passed on commit.

## Not done here / follow-ups

- The new `mddb-memory-guard` job is **declared, not yet installed** —
  units land via the normal jobs converge on idc03 after merge
  (same path batches 2–3 used). First live evidence: job-runs +
  `~/var/chaba/state/mddb-memory-guard.json`.
- D1 6h experiment decision review is due **2026-12-30** against the
  mddb-memory-sampler series — outside this session's window.
- D4 structural reprocessing fixes (incremental kanban-sync etc.)
  remain with their own job cards; no new card filed to avoid
  duplicating `fleet-chronic-job-failures-triage` coverage.

spec_coverage:
  - item: "D1 mddb-ops restart every 6h (or condition-based >1400M)"
    status: done
    note: "Applied 2026-12-23 (PR #414): OnCalendar 04,10,16,22:30 verified on-host; 7-day experiment review due 2026-12-30 — see card comms."
  - item: "D2 leader+cms guard restart at >90% MemoryHigh"
    status: done
    note: "scripts/mddb/memory-guard.py + mddb-memory-guard job declared in this commit; covers mddb/mddb-ops/mddb-cms; installs on next idc03 jobs converge."
  - item: "D3 raise caps for healthy-but-at-cap jobs"
    status: done
    note: "Remaining 8 raises landed here + 6 earlier (batches 2-3); regenerated units committed."
  - item: "D4 fix full-reprocessing jobs (kanban-sync, cached-videos, starboard-tracker)"
    status: partial
    note: "Caps deliberately unchanged per D4; structural fixes tracked on the jobs' own (done) cards + fleet-chronic-job-failures-triage; no new card filed."
  - item: "D5 mddb-backup rc=1 is its own bug"
    status: done
    note: "Carded: timer-alert-idc03-mddb-backup (backlog, auto_done_when job_green:mddb-backup@idc03)."
  - item: "D6 per-service memory.current in host-status collector"
    status: done
    note: "Satisfied by mddb-memory-sampler (PR #410, 5min series to mddb-memory-series.jsonl, 30d retention) — the curve D6 wanted exists; host-status-snapshot.yml integration not added."
  - item: "Pre-registered experiment: 6h ops cadence, 7-day review"
    status: partial
    note: "Experiment running since 2026-12-23; success criteria recorded on card; decision review 2026-12-30."

lessons:
  - ssot.jobs.yml changes require re-running render-jobs.py for EVERY affected host AND render-jobs-catalog.py before commit — the pre-commit drift gate blocks otherwise.
  - tests/ops/test_render_jobs.py MIGRATED table pins expected TimeoutStartSec per job — bump the pin when raising a migrated job's timeout.
  - devin-dispatch-watch had no explicit timeout and silently inherited the renderer's 5m default; p95 telemetry near the cap is invisible until you read job-runs.jsonl.
  - Hand-installed units that carry ExecStartPre/Post hooks (ada-pi-orch-bench) are their deployed source of truth — ssot timeout edits there are no-ops live.
  - memory.peak is since-boot only; a threshold guard on memory.current/memory.high (memory-guard.py) is the workable condition trigger until a real leak curve exists.
