# Dispatch outcome — trading-trendline-live-signal-adapters (OPS-2764)

Session: 25691219-225241-goal-first-trendline-god-emits on tony-dell
(worktree `dispatch-wt-25691219-225241-goal-first-trendline-god-emits`,
branch `dispatch/25691219-225241-goal-first-trendline-god-emits`).

## What changed

`experiments/trading-strategy-eval/` — first trendline God
(`trend-donchian-index`, T4 index-only Donchian breakout) now emits
real daily signal state on both surfaces:

**`shadow_alerts.py`** (+345):
- `donchian_index_signal(data_dir, overlay=None)` — frozen T1 state
  machine `trendline_eval.donchian_position` reused **verbatim**
  (`start=None`, full-history state) per index leg
  (idx-set50→set50.csv, idx-set100→set100.csv, idx-mai→mai.csv).
  Canonical live cell `n120-donchian-low-20` on all three legs
  (family flagship; matches the card's 120d-high/20d-low examples).
  Returns per-leg `{state: flat|long, entry_trigger, exit_trigger,
  dist_to_channel, as_of, close, cell, entry_date, last_trade,
  n_trades, trades}`; `dist_to_channel` = signed fraction to the
  governing trigger. `overlay` appends a synthetic bar for the
  postclose intraday path. Missing CSV → `state: None` + `error`,
  never a crash.
- `diff_donchian_index` — mirrors `diff_mai`'s `trades_seen`
  bootstrap: first run marks history seen, opens journal episodes
  for already-long legs, emits **no** alerts; afterwards each new
  BUY/SELL in the engine's trade list emits a staged event +
  journal record (exit folds the episode, outcome net of 0.15%/side
  via `_donchian_outcome`, exit_reason `donchian-low-break`).
- `alert_text_donchian_index` — 7-point staged `[SETUP]`/`[EXIT]`
  card, same shape as `alert_text_mai`; notes index legs are
  benchmark/signal-quality expressions, not independently tradable.
- `eod_mark` resolves index pseudo-tickers SET50/SET100/MAI (and SET)
  to the index CSVs via `INDEX_TICKER_CSV`; main dispatch branch +
  `legs_summary` in strat_state and the ops log line.

**`daily_loop.py`** (+185):
- `regime_inputs` snapshots `sa.donchian_index_signal(data_dir)` into
  `regime["donchian_index"]` (try/except → `errors[]`, never fatal).
- `regime_postclose` overlays each leg's latest `set_intraday` 1h
  close (`set50_bk/set100_bk/mai_bk_1h.csv` — all present in the
  data tier) and re-runs the state machine → reconcile/track see
  same-day transitions.
- `plan_trend_donchian_index` + `PLAN_BUILDERS` entry — actionable
  `what`: `ENTER — SET100 close X > prior 120-day high Y` /
  `EXIT — ... < prior 20-day low Z` / `LONG legs — hold; 20d-low
  exits armed` / `flat — monitor`. Fresh transitions are
  self-dating (engine `last_trade.date == as_of`), no dependence on
  shadow state. Per-leg `conditioners.donchian_legs` snapshot feeds
  the reconcile plan-check (new `elif sid == "trend-donchian-index"`
  branch flags post-close leg-state flips as deviations).
  `BENCH_CSV[sid] = None` (multi-leg, no single benchmark) and
  `ATTRIBUTION["donchian-low-break"]` added; `trigger_metrics` +
  `trigger_order` carry per-leg distance-to-trigger lines.

**`tests/test_trendline_live_signal.py`** (new, 10 tests): synthetic
index CSVs → breakout/breakdown at last close, overlay bar, plan
passive/actionable matrix, diff bootstrap→transition→silence, card
text. All pass; `test_candle_screen` still green (24 total).

## Result / verification

- `daily_loop.py brief --dry-run --data $DATA_DIR/gold-thb-usd-causality/data`
  → `trend-donchian-index: "what": "flat — monitor"` with real state
  (all 3 legs flat at 2026-12-18 close; SET50 981.27 vs 120d-high
  1097.21, SET100 2112.55 vs 2353.44, MAI 204.91 vs 230.32 —
  ~10% below entry triggers). Plan conditioners carry full per-leg
  snapshots. NOTE: verified in this worktree — the exec checkout
  (`~/CascadeProjects/chaba`) picks the code up post-merge via
  chaba-repo-sync; timers run that checkout.
- `shadow_alerts.py --dry-run --no-refresh --no-publish --no-wiki`
  → `trend-donchian-index: as_of=2026-12-18
  state={'legs_summary': 'idx-set50:flat idx-set100:flat idx-mai:flat'}`
  — adapter NOT skipped, zero events (correct: no transitions).
- `daily_loop.py reconcile --dry-run` → 6 plan checks, 0 deviations.
- `python3 -m unittest tests.test_trendline_live_signal` → 10/10 OK.

## spec_coverage

  - item: "donchian_index_signal() in daily_loop.py (or shared module)
    returning {state, entry_trigger, exit_trigger, dist_to_channel,
    as_of} evaluated at each close"
    status: done
    note: "sa.donchian_index_signal in shadow_alerts.py (shared module
    option) — all spec keys + close/cell/trades; frozen
    trendline_eval.donchian_position verbatim; wired into
    regime_inputs + regime_postclose"
  - item: "PLAN_BUILDERS entry for trend-donchian-index emitting
    actionable 'what' on state (ENTER/EXIT/flat-monitor);
    _plan_is_passive folding is correct by design"
    status: done
    note: "plan_trend_donchian_index registered; ENTER/EXIT/hold render
    non-passive, all-flat folds passive — verified by unit tests +
    real-data brief --dry-run"
  - item: "shadow_alerts.py adapter branch so signal transitions emit
    staged alert cards (pattern: mai_signal/diff_mai)"
    status: done
    note: "diff_donchian_index + alert_text_donchian_index + dispatch +
    eod_mark index tickers; bootstrap suppresses history, transitions
    emit [SETUP]/[EXIT] staged cards"
  - item: "same pattern extended to trend-donchian (T1) and
    trend-pivot-trendline (T3) if the index adapter proves clean —
    T1 basket needs the monthly trend-funnel cohort; keep scope
    honest, index first"
    status: not-done
    note: "index adapter built + verified clean; T1/T3 extension
    deferred per spec's own 'index first' scope — T1 needs the monthly
    trend-funnel cohort, a separate card's worth of work"
  - item: "tests or a --dry-run verification showing a synthetic
    transition renders actionable"
    status: done
    note: "tests/test_trendline_live_signal.py — 10 synthetic tests
    covering breakout/breakdown transitions, plan passivity, diff
    bootstrap/emit/silence, card text; plus real-data dry-runs"
  - item: "Verify: daily_loop.py brief --dry-run prints
    trend-donchian-index plan with real state; shadow_alerts dry run
    shows adapter not skipped"
    status: done
    note: "both verified in worktree against $DATA_DIR lab data (see
    Result); exec-checkout verification lands post-merge"

## How to verify

```
cd experiments/trading-strategy-eval
python3 daily_loop.py brief --dry-run \
  --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --state-dir ~/set-eval/shadow-alerts | grep -A3 donchian-index
python3 shadow_alerts.py --dry-run --no-refresh --no-publish --no-wiki \
  --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --state-dir ~/set-eval/shadow-alerts | grep donchian
python3 -m unittest tests.test_trendline_live_signal -v   # from repo root
```

First real (non-dry) shadow_alerts run bootstraps silently — marks
`trades_seen`, opens episodes for any already-long leg, emits no
alerts; transitions after that produce staged cards + journal folds.

lessons:
- The dispatch compaction commit sweeps uncommitted worktree edits
  into the summary commit — after a resume, check `git show
  HEAD:<file>` before assuming prior edits are uncommitted; only
  files written after the compaction timestamp stay untracked.
- `_plan_is_passive` folds ANY 'what' containing flat/monitor — an
  all-flat EXIT day correctly stays passive; transition visibility
  comes from the shadow-alert staged cards, not the brief.
- Index-leg pseudo-tickers (SET50/SET100/MAI) needed INDEX_TICKER_CSV
  in eod_mark — without it journal marks would look for
  set100_stocks/SET50.csv and silently return None.
- donchian_index_signal must reuse te.donchian_position verbatim with
  start=None (full-history state machine) — re-implementing or
  windowing diverges live state from the scored cells.
- trades_seen keys are "leg:date:side" — bootstrap marks all engine
  history seen, so the first real run can never alert-spam past
  transitions.
