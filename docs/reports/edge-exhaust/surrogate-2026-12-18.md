# Surrogate model for edge-exhaust screen outcomes — 2026-12-18

Card `trading-surrogate-model` (OPS-2583, program edge-exhaust-signal-geometry).
Question: can a cheap model map **metadata + simple price stats** (no screen
runs) onto screen outcomes well enough to rank variants — validated by
leave-one-family-out (LOFO)?

## Verdict

**FAIL on the R² ≥ 0.3 gate — reported honestly.**

- Pooled leave-one-family-out R² on the within-family rank target:
  **-0.273** (screens-only, excluding the determinism-panel row dump:
  **+0.016**). Both far below 0.3.
- The surrogate **does rank within-family correctly for the signal-screen
  grid families** it was plausibly meant for: held-out `sig-daily`
  Spearman +0.72, `sig-intraday` +0.64, `regime-calendar` +0.47,
  `robust-costs` +0.80, `robust-ensemble` +0.59. For the 16 families with
  enough subgroups to score: median within-family Spearman **+0.04**,
  mean +0.14; 10/16 positive, 5/16 > 0.3, 4/16 > 0.5.
- In-sample R² with family identity as a feature is only **0.43** — even
  knowing the family, metadata+price-stats explain less than half the
  rank variance. Screen outcomes depend on things these features do not
  capture (per-variant trade-path geometry, regime timing, cost
  microstructure).

So: as a **cross-family** surrogate the approach fails. As a
**within-grid-family ranker** (e.g. "which horizon/signal combo in a
signal sweep is likely to survive") it shows real but modest skill —
worth a follow-up card if pre-screen pruning is wanted, not a replacement
for running the screens.

## Data assembled

`experiments/trading-strategy-eval/surrogate_screen.py` merges every
in-repo per-variant outcome artifact into one table — **16,873 variant
rows across 24 families** (`surrogate-2026-12-18-variants.csv.gz`, raw
y + feature columns). Sources:

| source | family | rows |
|---|---|---|
| signal-screen grids (daily/intraday/gold-1h) | sig-* | 624 |
| regime-calendar grid | regime-calendar | 889 |
| robust-{costs,ensemble,stability} | robust-* | 96 |
| spectral screen | spectral | 2,380 |
| causality screen | causality | 720 |
| ordinal-grammar grid | ordinal-grammar | 4,809 |
| lyapunov screen | lyapunov | 678 |
| candlestick screen | candlestick | 78 |
| sector-mom12-pit / sector-rotation / sector-ls | sector-* | 76 |
| mai-dual-mom / mom6-pit grids | *-grid | 144 |
| determinism panel | determinism-panel | 6,007 |
| tda-pilot, intraday-hours, session-intraday | misc screens | 181 |
| vi-th-book grid, cost-model-v2, respec-liqgate | book/cost evals | 104 |
| book scorecards (wave1, vi-scoreboard, vi-eval-costv2, pit-scorecard, registry pit_rescore/evaluation) | book-scorecards | 87 |

Headline outcome `y` per family is that artifact's own metric (edge,
sharpe, excess, -log10 p, survival flag→continuous); target for training
is `y_rank` = midrank percentile of y within (family, group) — scale-free
across heterogeneous metrics.

## Features (all computable without running a screen)

- **Signal/variant metadata**: parsed signal indicator, operator,
  lookback, direction (mom/rev), ensemble size; horizon in days
  (intraday bar counts converted: 4/7/35/175 bars → 0.5/1/5/21 d);
  lookback days, band width, top-N, selection granularity, cost
  multiplier, overlay flags, grammar params (alphabet size, n-gram n,
  pattern up-fraction, run stats), spectral params (λ, τ, filter degree),
  strategy/book/tag names.
- **Asset metadata**: asset, asset_key, asset_class (th-index,
  stock-universe, metal, fx, fund…), universe tag, PIT tag.
- **Cheap price stats** (`ast_*`, from `.dispatch-scratch/mai-proxy/basket`
  CSVs + `experiments/gold-thb-usd-causality/data/` + hurst-DFA
  report means): annualized vol, |daily ret|, total return, drift t-stat,
  recent/full vol ratio, 5-day variance ratio, max drawdown, history
  length; Thai-stock universe gets cross-sectional medians of the same.
  12 price series → attached per asset_key.

One-hot encoded categoricals → **350-column design matrix**.

## Method

`HistGradientBoostingRegressor` (300 iters, lr 0.06, 31 leaves,
min_samples_leaf 20, L2=1), seed 7. Validation: for each of 24 families,
train on all other families, predict the held-out family; pooled OOF R²
and pooled Spearman on `y_rank`; within-family Spearman computed per
`rank_sub` group (≥10 rows, >2 unique y and predictions) then averaged.
Binary `y_bin` (survive/pass flags) → per-family AUC where available.
Permutation importance on a 4k subsample of the in-sample model for the
"what it leans on" read (top: `f_lam`, `f_lookback_d`, `f_horizon_d`,
`f_mtf_score`, `f_pat_up_frac`, `ast_px_ann_vol` — i.e. the sweep
parameters themselves, not asset physics).

## Results — per-family LOFO

| family | n | OOF R²(rank) | within-fam Spearman | AUC |
|---|---|---|---|---|
| robust-costs | 75 | +0.541 | **+0.795** | — |
| sig-daily | 464 | +0.420 | **+0.720** | 0.598 |
| sig-intraday | 128 | +0.099 | **+0.640** | 0.657 |
| robust-ensemble | 21 | +0.115 | **+0.590** | — |
| regime-calendar | 889 | +0.220 | **+0.473** | — |
| lyapunov | 678 | -0.011 | +0.072 | — |
| book-scorecards | 87 | +0.004 | +0.059 | — |
| ordinal-grammar | 4,809 | -0.003 | +0.042 | 0.603 |
| sector-rotation | 24 | -0.036 | +0.032 | — |
| spectral | 2,380 | -0.054 | +0.019 | 0.464 |
| candlestick | 78 | -0.024 | -0.028 | 0.407 |
| intraday-hours | 49 | -0.445 | -0.039 | — |
| sig-gold1h | 32 | -0.665 | -0.115 | — |
| causality | 720 | -0.069 | -0.121 | — |
| sector-ls | 40 | -0.042 | -0.335 | — |
| mom6-pit-grid | 48 | -0.029 | -0.523 | — |
| cost-model-v2 | 18 | -0.005 | — | — |
| determinism-panel | 6,007 | -0.794 | — | — |
| mai-dual-mom-grid | 96 | -0.006 | — | — |
| respec-liqgate | 14 | -0.005 | — | — |
| sector-mom12-pit | 12 | -0.014 | — | — |
| session-intraday | 33 | -0.633 | — | — |
| tda-pilot | 99 | -0.022 | — | — |
| vi-th-book-grid | 72 | -0.036 | — | — |

(— = fewer than 10 rows in every rank subgroup, or <3 unique outcomes;
Spearman not defined.)

## Interpretation

- The families that rank are exactly the **regular parameter sweeps**
  (signal × horizon grids, robustness legs). There the mapping
  "lookback/horizon/signal-type → edge" is shared across sibling
  families, so a model trained on `sig-intraday` + `regime-calendar` +
  `robust-*` transfers to held-out `sig-daily`.
- Row-level families (determinism-panel 6k rows, ordinal-grammar 4.8k,
  spectral 2.4k) dominate the pooled R² and have near-zero or negative
  transfer — their outcomes depend on per-cell path geometry that
  metadata cannot see. `determinism-panel` alone (36% of rows) is the
  single biggest drag: R² -0.79.
- `sig-gold1h`, `session-intraday`, `intraday-hours` fail hard —
  intraday microstructure outcomes are not predictable from daily-bar
  price stats.
- Cheapest useful takeaway: for **signal-screen grids specifically**,
  a surrogate trained on past sweeps ranks the next sweep's variants
  with Spearman ~0.5–0.8 — enough to prune obviously-dead parameter
  regions before paying for a screen run, not enough to skip screens.

## Reproduce

```bash
~/gold-jump-bakeoff/venv-dl/bin/python \
  experiments/trading-strategy-eval/surrogate_screen.py \
  --out-json docs/reports/edge-exhaust/surrogate-2026-12-18.json \
  --out-csv /tmp/surv-variants.csv   # ~5 min; gzip into
                                   # surrogate-2026-12-18-variants.csv.gz
```

Artifacts: this report, `surrogate-2026-12-18.json` (metrics + feature
list), `surrogate-2026-12-18-variants.csv.gz` (assembled table),
`experiments/trading-strategy-eval/surrogate_screen.py` (assembler +
model). System python3 lacks sklearn; used the `venv-dl` env already on
tony-dell.
