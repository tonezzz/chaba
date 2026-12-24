# Dispatch outcome — gold-lab-jump-hazard (OPS-2300)

Card: `gold-lab-jump-hazard` — predictive-maintenance-style jump-hazard
score for XAU. Resumed a prior attempt in this worktree (run.1 wrote
`research/jump_hazard.py` then rate-limited; run.2/3 died early).

## What changed (commit on dispatch branch)

1. `experiments/gold-thb-usd-causality/research/jump_hazard.py` (new,
   ~830 lines) — full phase-1+2 research script. Fixed three bugs the
   prior attempt never reached (it died before first run):
   - `Rolling.std()/sum(min_periods=)` → `rolling(w, min_periods=)`
     (pandas API).
   - `add_labels` tail-NaN used `.iloc` with column labels → `.loc`.
   - **HGB crash on all-NaN feature columns** (sklearn binning
     `sliding_window_view` on empty `distinct_values`) — silently zeroed
     every hgb prediction for sets containing sentiment/knn/hy_oas.
     Fixed by dropping per-train-window all-NaN columns (same effective
     set the LR imputer already used).
   - `event_study()` call missing `score_col` arg.
   - Added `lr_walk_contribs()`: exact additive LR contributions
     (x_std·coef) per day + monthly coef-importance table for the
     primary combos — jump_hazard.csv now carries real top-feature
     contributions, not z-score proxies.

2. `docs/reports/2026-12-13-gold-jump-hazard.md` — full report.

3. Runtime artifacts (gitignored `data/`): `jump_hazard.csv` (5,451
   rows: date, xau_ret, p_up_h1/h5, score_h1/h5, top_pos/neg per
   horizon), `jump_hazard_report.json`, 12 pred checkpoints,
   `fred_<SID>.csv` caches (8 FRED series hand-fetched via curl —
   fredgraph.csv works but is slow/flaky via urllib).

## Results (headline)

- Base rates: up-jump >+2.5% = 1.38%/day (h1), 6.37%/5d (h5).
- Top-decile lift (LR, pooled monthly walk-forward OOS 2014-02→2026-12):
  h1 = 3.81×, h5 = **4.08×** (25.1% vs 6.16% base; Brier 0.0553 beats
  climatology 0.0578 — only combo that does).
- **Phase-2 hypothesis supported**: credit-FRED leg alone beats
  gold+local at both horizons; AB combined dilutes it. Stable coefs:
  vix, dfii10, baa10y, dtwexbgs, stlfsi, sofr_effr, hy_oas_d20.
- Event study: h5 score ≥0.90 in prior-5d for **8/12 covered jumps
  (67%) vs 17.3% baseline (~3.9× enrichment)** — COVID melt-up scored
  ~0.98–1.00 all week before; Brexit, 2014-12, 2022-12 also lit.
  h1 weaker (headline surprises). Honest misses documented.
- Verdict (recommendation only): earns a **paper/informational slot in
  tech_snapshot**, NOT a Telegram alert — 30–60d paper accumulation
  first per card; alert on score≥0.90 sustained ≥2d, h5 only.

## How to verify

- Report: `docs/reports/2026-12-13-gold-jump-hazard.md`
- Re-run: `cd experiments/gold-thb-usd-causality &&
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
  research/jump_hazard.py` (needs `data/` — symlink or real; FRED
  caches in `data/fred_*.csv`, `--refresh-fred` to refetch).
- Checkpoints make reruns cheap; delete `data/jump_hazard_preds_*.csv`
  to force refit.

## Lessons

- HistGradientBoostingClassifier crashes (`window shape cannot be
  larger than input array shape`) on train windows where ANY feature
  column is all-NaN — sklearn's LR pipeline hides this via
  SimpleImputer's keep_empty_features=False. Drop all-NaN cols per
  window before HGB.
- Rare-event walk-forward needs a MIN_POS floor tuned to the label's
  base rate: MIN_POS=8 on 1260d starved h1 (>2.5%/day ≈ 12 median but
  dips to 5) and silently skipped 29 months incl. COVID + the whole
  2024-25 melt-up. MIN_POS=4 restored full coverage; a hazard score
  that goes dark in calm regimes is useless.
- `fredgraph.csv` fetch via urllib timed out but curl works (~10s/series)
  — pre-seed `data/fred_<SID>.csv` (`date,close` cols) when scripting
  FRED pulls.
- pandas 3.x: `Rolling.std()/sum()` take `min_periods` on `.rolling()`,
  not the method; `.iloc` rejects column labels (use `.loc`).
- Dispatch worktree `data/` here was pre-symlinked to the exec checkout
  by run.1 — new outputs (jump_hazard*, fred_*) land worktree-local and
  stay gitignored; safe.
