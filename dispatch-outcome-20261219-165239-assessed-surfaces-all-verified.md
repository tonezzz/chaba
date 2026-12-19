# Dispatch outcome — trading-tg-report-trendline-integration

Card: `trading-tg-report-trendline-integration` (branch
`dispatch/20261219-165239-assessed-surfaces-all-verified`, commit
`463c0370a00`). V1 + V2 built and dry-run verified; V3+ untouched per
spec. No push, no deploy, no unit changes (code-only — tony-dell picks
it up via chaba-repo-sync after merge).

## What changed

**V1 — generic rule-plan builder** (`experiments/trading-strategy-eval/daily_loop.py`)
- New `plan_declared()`: any active registry strategy declaring
  `plan:{cadence,gate_inputs,entry_text,exit_text,review_note}` gets a
  mechanical daily plan — `PLAN_CADENCE_WHEN` maps cadence to the
  `when` line, `entry_text`→why, `exit_text`→invalidation,
  gate_inputs+review_note→notes/conditioners. Rendered monitor-only by
  design (declared rule is the contract; live flat/armed state still
  needs a per-strategy signal adapter).
- `run_brief` dispatch order: bespoke `PLAN_BUILDERS[sid]` →
  `plan_declared` when `defn.plan` exists → old "monitor — no daily
  adapter yet" fallback.
- `strategy-registry.json`: added a `plan` block to
  `trend-pivot-trendline` (T3 — its own note said the plan adapter
  "arrives with the sibling TG-integration card"); refreshed stale
  phase-0 `review_note`s on T1/T2/T4 to the phase-1 verdicts.

**V1b — shadow_alerts roster widened** (`shadow_alerts.py`)
- Loop was `registry.wave_1` only (frozen at mai-dual-momentum). Now
  roster = wave_1 ∪ every strategy at `candidate|incubate-paper`, via
  new `ALERT_STATUSES` (aliased as `daily_loop.ACTIVE_STATUSES` so the
  plan set and alert set can't drift).
- Documented why this is safe: per-sid adapter dispatch
  (`basket_signal`/`mai_signal`, else "no shadow-alert adapter,
  skipped") remains the real activation gate — roster membership
  alone emits nothing. A new God gets transition alerts the moment an
  adapter exists, zero roster edits.

**V2 — two-tier brief** (`daily_loop.py`)
- `brief_text()` unchanged = FULL detail body. New
  `_regime_sentence()` + `brief_card_text()`: TG + /publish body is now
  ≤8 lines worst case — 1 plain-language regime line (SET up/downtrend
  6m, 126d, MAI vs SMA200, USDTHB 6m), only actionable/non-flat plans
  expanded one line each (cap 5, overflow noted), flats collapsed to
  "N flat/passive plans, M open positions" + journal link, optional
  DATA WARNINGS line.
- `_plan_is_passive()` extracted from `_plan_sort_key` (same keywords).
- `/publish` sinks + idempotency-key scheme unchanged (hash still over
  the sent body). Full detail stays durable in the wiki journal
  'Daily plan' table (same plan journal records), the reconcile body,
  and new `loop_state.briefs[day].full_body` + `card_lines`.
- NO-OP days still post every morning — never silence — they render
  slim (today's all-flat board → 2-line card vs ~48-line body).

## Verification (all dry-run, shared data tier `$DATA_DIR/gold-thb-usd-causality/data`)

- `strategy-registry.json` re-parses; `py_compile` clean on both
  scripts (scratch `/tmp/dl-venv` with pandas/numpy — no repo venv).
- `daily_loop.py brief --dry-run`: 10 active strategies all produce
  plan records; the 3 trendline candidates render via `plan_declared`
  ("monitor — declared rule plan"); bespoke builders unchanged.
- `brief_card_text` live render: 2 lines on today's board; line
  budget math 1+5+1+1=8.
- `daily_loop.py reconcile --dry-run`: clean, shadow_books=2.
- `shadow_alerts.py --dry-run --no-refresh --no-publish --no-wiki`:
  iterates all 10 active sids; mai-dual-momentum computes
  (as_of 2026-12-18 FLAT); other 9 log adapter-skip; 0 events/writes.

## Not done / follow-ups

- V3+ per spec: conditioner labels, quiet-day slim mode,
  portfolio-pulse weekly TG decision, SET-topic vs ChabaGold
  divergence — not built.
- Live TG/wiki/publish proof happens on tony-dell's next 08:45/17:30
  ICT runs after merge (dispatch does not deploy; jobs reach the exec
  checkout via chaba-repo-sync).
- Trendline live signal state still needs a real adapter (e.g. a
  Donchian state computation) before plans can say flat/armed —
  monitor-only is honest until then.
- Trail doc: `docs/ssot/jobs/trading/2026-12-19-tg-report-trendline-integration.yml`.

lessons:
- shadow_alerts' per-sid `if/elif sid in (...)` adapter dispatch meant widening the roster was a 3-line change — the roster was never the real gate, the adapter was. Check the dispatch before assuming a "frozen list" needs new code per strategy.
- daily_loop plan records already carry everything the wiki 'Daily plan' table needs (what/when/why/invalidation) — slimming the TG body required zero wiki/render changes; verify the durable surface before duplicating detail into the message.
- `brief` dry-run does not print the rendered body — import the module and call `brief_card_text`/`brief_text` directly against `regime_inputs($DATA_DIR/...)` for fast render checks.
- No pandas on con01 stock python and no repo venv in worktrees — `python3 -m venv /tmp/x && pip install pandas numpy` is the quick scratch env for dry-runs.
