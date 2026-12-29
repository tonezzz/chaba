# Dispatch outcome — trading-program-tg-milestone-events

Card: `trading-program-tg-milestone-events` (OPS-2759)
Branch: `dispatch/20261230-052247-daily-brief-pulse-gives-regist`
Commit: `a8e7bf96f3c`

## What changed

- **`experiments/trading-strategy-eval/registry_milestones.py`** (new) —
  the small checker. `diff(state, registry, today)` is a pure function
  that snapshots every strategy's status/outcome/verdict leaf signature
  plus all declared holdout windows and returns milestone events:
  `verdict-change` (any status/outcome/verdict leaf flip — covers
  candidate verdict flips and book promote/retire), `holdout-close`
  (end <= today, fired once per window), `holdout-change` (window
  start/end moved = re-freeze, a contract event), `strategy-removed`.
  First run seeds signatures silently; holdout closes still fire on
  first run. `summarize()` collapses all events into ONE title+body;
  `publish()` posts a single `kind=milestone` event to board-api
  `/publish` with `sinks: [board, telegram, json]`, idempotency key
  `registry-milestones:<date>:<sig>` — the publication.py noise policy
  routes it to the 'SET stocks' TG topic exactly like the daily brief.
  Standalone CLI: `--registry/--state/--today/--publish/--api`.
- **`strategy-registry.json`** — new top-level `holdouts[]` block making
  the family-shared trendline window machine-readable
  (`trendline-god-family`, 2026-12-19 -> 2027-06-30, 6 member
  strategies). Per-strategy `holdout{start,end}` (sector-mom12 ->
  2027-03-31) and `holdout_start`/`holdout_end` (vi-quality-value,
  open-ended) were already machine-readable and are read as-is — no
  date duplication, so no drift between two declarations of the same
  window.
- **`daily_loop.py` `run_brief`** — after the plan loop it runs
  `rm.diff(loop["registry_milestones"], registry, day)`; on any events
  it posts the one aggregated `/publish` (separate idem key from the
  daily brief's). State commits only on publish success (or
  `--no-publish`), so a failed post retries next run instead of being
  swallowed; quiet days commit the baseline silently. Dry-run reports
  `registry_milestones` in the JSON output without writing.
- **`ssot.jobs.yml`** — `trading-daily-brief` note extended (v3) to
  document the checker, its state key, and the holdout declaration
  shapes. No new unit — rides the existing 08:45 ICT timer on
  tony-dell, so no install evidence is owed.

## Verification

- Seed run on the real registry: 0 events, state persisted
  (`registry_milestones.py --state /tmp/rm-state.json`).
- Synthetic diff: flipped `sector-mom12` status + moved the trendline
  holdout end into the past -> exactly 3 events
  (verdict-change, holdout-change, holdout-close) with correct detail
  strings; immediate re-run -> 0 events (notify-once dedupe works).
- New strategy appearing in registry seeds silently (no event) —
  registrations are routine churn, not milestones.
- `strategy-registry.json` and `ssot.jobs.yml` both parse clean;
  `daily_loop.py` passes `ast.parse` (full import needs the tony-dell
  venv — numpy/pandas absent in this worktree).
- Live fire path untested end-to-end: first real `run_brief` on
  tony-dell (next 08:45 ICT after merge+sync) will seed
  `loop_state.registry_milestones` silently — no TG ping expected
  until the first real milestone (earliest: sector-mom12 holdout close
  2027-03-31).

spec_coverage:
  - item: "small checker that diffs strategy-registry.json statuses + holdout dates"
    status: done
    note: registry_milestones.py diff() — status/outcome/verdict sig + holdout windows vs loop_state
  - item: "posts ONE /publish event to the Telegram sink via publication.py noise policy — milestone-only, never heartbeat"
    status: done
    note: run_brief posts one aggregated kind=milestone to /publish sinks board+telegram+json, only when events fire; idem-keyed
  - item: "holdout closes fire (sector-mom12 -> 2027-03-31, trend-donchian -> 2027-06-30)"
    status: done
    note: holdout-close events; both windows now machine-readable (per-strategy field + new holdouts[] block)
  - item: "candidate verdict flips / book promotes/retires fire"
    status: done
    note: verdict-change signature covers status + decision.outcome/verdict + nested verdict leaves
  - item: "holdout dates machine-readable: add holdouts block OR parse program-ledger"
    status: done
    note: chose the holdouts[] block (chose schema over ledger parsing — ledger is prose, registry is SSOT)

lessons:
  - "registry_milestones state lives in loop_state.json on tony-dell — a dispatch worktree can't exercise run_brief end-to-end (no venv/data); verify diff logic via the module CLI with --state/--today."
  - "daily_loop.py run_brief assigns `results` AFTER the plans loop — hook milestone state early but merge into results late or the key is silently overwritten."
  - "strategy-registry.json already mixes holdout shapes (holdout{}, holdout_start/end, prose) — the checker reads all three; new family-shared windows go in top-level holdouts[], never duplicated per-member."
