# dispatch-outcome — trading-daily-loop-split

## Summary

No-op close-out: the card's work was already shipped and merged before this
dispatch ran. Attempt 1 died on the devin-lane fleet concurrency gate without
doing anything; meanwhile the same work had been processed inline on
tony-dell (card comms 2026-12-30 16:39) and landed as PR #570 —
`refactor(trading): split daily_loop.py into looplib/ + strategies/ (OPS-3709)`
(commit `dffeb468650`, merged 2026-12-30 16:41, ancestor of this worktree's
HEAD).

Verified current state against the spec's done condition:

- `experiments/trading-strategy-eval/daily_loop.py` is now **752 lines** (was
  3,872) — pure orchestration: `run_brief` / `run_reconcile` / `main` plus
  back-compat re-exports, dispatching through `strategies.PLAN_BUILDERS`.
- `experiments/trading-strategy-eval/strategies/` exists with one adapter
  module per bespoke active strategy: `mai_dual_momentum.py`,
  `sector_mom12.py`, `sector_mom12_ls.py`, `session_intraday.py`,
  `set_daily_gainer_ls.py`, `vi_quality_value.py`, `trend_donchian_index.py`,
  plus `_common.py` (shared plan helpers) and `declared.py` (mechanical
  registry-declared `plan:{cadence,gate_inputs,...}` fallback so new active
  strategies need zero Python).
- `looplib/` holds the 15 extracted support modules (journal, marks, state,
  publish, text, registry, market, etc.) — journal.jsonl / marks.jsonl /
  loop_state.json shapes, `/publish` idempotency keys, and wiki output all
  preserved verbatim (AST-driven move, zero logic edits per commit message).
- The "monitor — no daily adapter yet" contract is intact
  (`daily_loop.py:212`) — active strategies with no builder and no declared
  plan still get the explicit monitor plan, never silence.
- All modules `py_compile` clean. End-to-end `brief --dry-run` cannot run in
  a dispatch worktree (no venv/numpy, no live data dir — known pitfall); the
  byte-identical dry-run was verified by the original dispatch and recorded
  in the merge commit ("22 plans, only timestamp differs").

Interface deviation (honest note): the spec sketched
`plan(date)` / `transitions(state)->alerts` / adapter-metadata dict. Shipped
shape is a uniform builder signature
`plan_<sid>(defn, strat_state, regime, folded) -> plan record` where the
record itself carries `strategy_id`/`method`/`invalidation`; alert
transitions remain in `shadow_alerts.py` (still the single writer of
signal-transition records, per its own contract). The done-condition gate —
orchestrator-only daily_loop, per-strategy adapter files, byte-identical
dry-run — is fully met; the literal interface names were not.

spec_coverage:
  - item: "introduce experiments/trading-strategy-eval/strategies/ with one adapter module per ACTIVE registry strategy"
    status: done
    note: "strategies/ has bespoke modules for all 6 named actives + trend-donchian-index; remaining active strategies ride plan_declared (registry plan:{...}) or the explicit monitor fallback — matches 'strategies without an adapter keep monitor plan' contract"
  - item: "common interface: plan(date)->plan record, transitions(state)->alerts, adapter metadata {strategy_id, method, invalidation source}"
    status: partial
    note: "uniform plan_<sid>(defn,strat_state,regime,folded)->record with method/invalidation fields shipped; transitions(state)->alerts not split — shadow_alerts.py remains single alert writer by design"
  - item: "daily_loop.py becomes thin orchestrator reusing card-1 ledger/publish core"
    status: done
    note: "752-line orchestrator; dispatch via PLAN_BUILDERS/plan_declared/monitor fallback; journal+publish via looplib"
  - item: "journal.jsonl/marks.jsonl/loop_state.json formats UNCHANGED; /publish idem keys unchanged; wiki output unchanged"
    status: done
    note: "looplib/{journal,marks,state,publish,text}.py moved verbatim; consumers (shadow_alerts.overlay_marks, reconcile) untouched"
  - item: "all 6 active strategies keep identical plan content — verify by diffing dry-run brief"
    status: done
    note: "verified by original dispatch pre-merge (byte-identical, timestamp-only diff, 22 plans); cannot re-run in worktree (no venv/data)"
  - item: "daily_loop.py < ~800 lines of orchestration only"
    status: done
    note: "752 lines, 5 top-level defs"

lessons:
  - "Card dispatch retries can arrive after the work already merged via an inline/process-inline path — always check `git log -- <target files>` and card comms for a 'Processed inline'/'SHIPPED' entry before implementing; this one was a pure verify close-out."
  - "Dispatch worktrees still can't run trading dry-runs end-to-end (no venv/numpy/data) — verify refactors structurally (py_compile, PLAN_BUILDERS coverage vs registry ACTIVE_STATUSES, fallback contract grep) and lean on the merge commit's recorded verification."
