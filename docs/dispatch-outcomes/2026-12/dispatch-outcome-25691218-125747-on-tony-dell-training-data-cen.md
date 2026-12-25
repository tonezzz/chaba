# Dispatch outcome — trading-surrogate-model (OPS-2583)

## What was done

Built `experiments/trading-strategy-eval/surrogate_screen.py`: a single-file
assembler + model that merges every in-repo per-variant screen outcome
(census ledger, edge-exhaust report grids/JSONs, scorecards, strategy
registry) into one variant table — **16,873 rows across 24 families** —
with features computable without running any screen (parsed signal/horizon/
lookback/grammar/spectral params + asset price stats from local CSVs and
published hurst-DFA means). Trained `HistGradientBoostingRegressor` on the
within-(family,group) rank target; validated leave-one-family-out.

## Result — honest FAIL on the R² ≥ 0.3 gate

- Pooled LOFO R² = **-0.273** (screens-only excl. determinism-panel = +0.016);
  in-sample R² with family identity = 0.43.
- Within-family ranking DOES work for regular parameter sweeps:
  held-out sig-daily Spearman +0.72, sig-intraday +0.64, regime-calendar
  +0.47, robust-costs +0.80, robust-ensemble +0.59. Median across 16
  scored families +0.04; 5/16 > 0.3.
- Row-level families (determinism-panel 6k rows, ordinal-grammar 4.8k,
  spectral 2.4k) have ~zero/negative transfer — outcomes depend on
  per-cell path geometry metadata can't see.

Conclusion in report: surrogate is not viable cross-family; it has modest
real skill as a within-grid-family pre-screen ranker (prune dead parameter
regions before paying for a screen run). Follow-up card-worthy if wanted.

## Deliverables (committed on dispatch branch, not pushed)

- `docs/reports/edge-exhaust/surrogate-2026-12-18.md` — report + verdict
- `docs/reports/edge-exhaust/surrogate-2026-12-18.json` — metrics,
  per-family table, feature list
- `docs/reports/edge-exhaust/surrogate-2026-12-18-variants.csv.gz` —
  assembled variant table (16,873 rows)
- `experiments/trading-strategy-eval/surrogate_screen.py` — reproducible
  pipeline (~5 min via `~/gold-jump-bakeoff/venv-dl/bin/python`;
  system python3 lacks sklearn)

## How to verify

```bash
~/gold-jump-bakeoff/venv-dl/bin/python \
  experiments/trading-strategy-eval/surrogate_screen.py \
  --out-json /tmp/surv.json --out-csv /tmp/surv.csv
# expect: assembled 16873 rows; POOLED OOF R2≈-0.27; gate=False
```

lessons:
- pandas 3.x: string columns have dtype 'str', not object/'string' — detect categoricals via `not is_numeric_dtype and not is_bool_dtype`, or astype(float) blows up on values like 'metal'.
- Feature columns prefixed `ast_` were silently dropped by a `startswith("f_")` selector — asset price stats never reached the model on the first pass; always audit that engineered columns survive into X.
- LOFO pooled R² on a rank target is dominated by the largest row-level families (determinism-panel = 36% of rows, R² -0.79); report screens-only pooled R² alongside or the verdict is decided by one dump family.
- sklearn is absent from system python3 on tony-dell; `~/gold-jump-bakeoff/venv-dl/bin/python` has pandas+sklearn+scipy and works headless.
