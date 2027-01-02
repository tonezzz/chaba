# Dispatch outcome — iteration-sublime-scheduler

Card: `iteration-sublime-scheduler` — give `ssot.production-lines.yml`
`sub_lines` a first-class scheduling mechanic so DECIDE chooses which
sub-line runs each iteration, including `phase:between-iteration` work
on its own cadence.

## What changed

PR #697 (OPS-3935/3936) had already shipped the skeleton: object
sub_lines `{id, phase, cadence, cost, emits}`, `_due_sublines()` gating
on `last_proposed` in `sublines-state.json`, and the
`would-run-subline` verdict. This dispatch closes the remaining spec
gaps:

- **`jobs:` field** — `sub_lines` objects may now declare the
  emit_run producer job ids whose ledger runs define `last_run`
  (`docs/ssot/infrastructure/ssot.production-lines.yml`, header comment
  documents the schema). Declared on all three real between-iteration
  sub-lines: `agent-work/opencode-feedstock` → `[opencode-feedstock]`,
  `agent-work/trading-research-producers` →
  `[trading-lifecycle-sweep, trading-exploration-catalog]` (weekly
  producers only — the daily members would pin last_run inside the
  window), `intake-services/session-hygiene-audit` →
  `[session-hygiene-audit]`. All four ids verified present in
  `ssot.jobs.yml` with `emit_run: true`.
- **COLLECT-side emit_run evidence** (`scripts/board/dispatch_iteration.py`)
  — `_subline_run_evidence()` lazily imports `scripts/lib/jobruns.py`
  and reads the MDDB `job-runs` collection (30-day window,
  `job_id`-filtered server-side) for the newest run per declared job:
  `last_ts/last_rc/last_host/runs/failures/hosts`. A failed read
  returns `None` and every sub-line degrades to proposal-cadence
  gating rather than mass-overdue.
- **last_run gating** — `_subline_status()` computes per-sub-line
  `due`/`basis`: `emit_run` basis compares `now - last_run >=
  cadence_s` (never-ran or stale producer stays due — the overdue
  signal); `proposal` basis keeps the old `last_proposed` window for
  sub-lines without `jobs:` or when the ledger is unreachable.
- **Inbox signals** — `_subline_inbox()` matches the newest-20
  focus-inbox heads COLLECT already reads against the sub-line id/key/
  job ids; matches attach to the plan item's `subline.inbox`.
- **Carried streak** — `decide()` reads `prior["__sublime__:<key>"]`
  and carries the streak while the verdict stays
  `would-run-subline` (same hysteresis as card verdicts); reason
  strings are basis-aware (emit_run shows last_run/rc/host-count).
- **Per-tick ledger** — `run_once()` writes
  `decision.summary.subline_runs` for EVERY declared sub-line every
  tick (due or not) and persists `last_run` next to `last_proposed` in
  `sublines-state.json`.
- **Retro stats** (`scripts/board/iteration_retro.py`) — `analyze()`
  builds a `sublines` report (proposals, ticks_seen, due_ticks,
  first/last_due_at, last_run/rc/hosts, basis, jobs) from
  `decision.summary.subline_runs` plus `kind=subline` plan items for
  older ledger rows; `render()` emits a "sub-lines
  (between-iteration)" section.

## Verification

- `pytest tests/board/test_dispatch_iteration.py
  tests/board/test_iteration_retro.py` — **121 passed** (new tests:
  jobs parsing, emit_run gating matrix, carried+inbox, run_once
  subline_runs summary round-trip, real-file schema validation,
  retro subline stats). Also fixed a pre-existing
  `unittest.mock` import gap that failed standalone runs.
- `node scripts/ssot-validate-all.mjs` — 12,410 files, 0 errors.
- Live emit_run smoke on this host: `opencode-feedstock` → 39 runs,
  last 2027-01-02 10:17 rc=0 (not due, 30m cadence);
  `session-hygiene-audit` → 4 runs across idc02/mn01/tony_dell/
  tony_omen, last 05:13 rc=0 (not due, daily); `trading-research-
  producers` jobs returned no runs in the 30d window → due=True,
  `last_run=never` — either genuinely overdue or an emit_run gap;
  either way the carried-streak escalation is the designed signal.

## Caveats

- `jobs:` is an additive extension beyond the literal spec schema —
  sub-lines without it keep the proposal-cadence fallback, so the
  mechanic degrades gracefully.
- MDDB job-runs was intermittently slow during verification (broad
  unfiltered queries time out; `job_id`-filtered reads — the only
  kind this code issues — worked). `trading-lifecycle-sweep` /
  `trading-exploration-catalog` returned zero envelopes in-window
  despite sweep artifacts through 2026-12-27 — worth a follow-up look
  at whether those units' emit_run docs reach the ledger.

spec_coverage:
  - item: "Schema: sub_lines objects {id, phase, cadence, cost, emits}; bare strings = phase:per-tick (backward compat)"
    status: done
    note: "shipped in #697; extended with optional jobs: here; test_ssot_subline_objects_schema validates the real file"
  - item: "phase:per-tick — items flow catalog->decide each tick"
    status: done
    note: "unchanged; string/per-tick entries never enter _sub_lines and stay silent"
  - item: "phase:between-iteration — COLLECT reads emit_run ledger + inbox signals; DECIDE tracks last_run; would-run-subline only when now-last_run >= cadence"
    status: done
    note: "jobs: -> _subline_run_evidence (lib.jobruns) + _subline_inbox; emit_run basis gates on last_run; proposal fallback documented"
  - item: "decide() addition: cadence gate + would-run-subline + last_run persistence + carried-streak hysteresis"
    status: done
    note: "carried streak on __sublime__:<key> prior verdicts; last_run persisted in sublines-state.json"
  - item: "iteration_retro.py reports per-sub-line run stats"
    status: done
    note: "analyze().sublines + render() section; test_subline_stats covers it"
  - item: "FIRST CONSUMER: OPS-3935 session-hygiene-audit as intake-services sub-line, between-iteration, daily, cost zero"
    status: done
    note: "declared in #697; jobs:[session-hygiene-audit] added; live ledger shows 4-host runs"
  - item: "DONE WHEN: sub-line objects schema validated"
    status: done
    note: "test_ssot_subline_objects_schema + ssot-validate-all 0 errors on 12,410 files"
  - item: "DONE WHEN: would-run-subline verdicts appear in shadow plans for due sub-lines"
    status: done
    note: "run_once test asserts plan items; live smoke shows trading-research-producers due under emit_run basis"
  - item: "DONE WHEN: OPS-3935 timer declared in ssot.jobs.yml and signals flow COLLECT->DECIDE"
    status: done
    note: "timer declared by #697; emit_run envelopes verified live; inbox matching implemented"
  - item: "DONE WHEN: retro reports per-sub-line stats"
    status: done
    note: "iteration_retro.py sub-lines section"

lessons:
  - "jobruns.fetch_runs sorts ascending — newest envelope is runs[-1]; job_id filter is server-side meta, keep windows job-scoped or MDDB times out."
  - "Pre-existing unittest.mock AttributeError: the board test file relied on another module importing it — add 'import unittest.mock' when touching it."
  - "Emit_run 'job unseen in window' and 'ledger unreachable' are different signals — keep them distinct (due vs proposal-fallback) or a dead producer hides as a heartbeat."
