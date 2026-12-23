# Dispatch outcome — gold-lab DXY/US10Y feature variant (OPS-2426 H-C follow-on)

Card: `gold-lab-add-dxy-as-feature-correlate-va-65ee7e`
Branch: `dispatch/20261215-084144-follow-on-to-ops-2426-h-c-docs`

## What happened

The two prior attempts crashed (exit=1, provider rate-limit / service
failures) **after** the work had already landed on the branch. This run
verified the deliverables are complete and committed rather than
re-implementing:

- `experiments/gold-thb-usd-causality/research/jump_hazard.py` (commit
  `83d00243fa8`, fortune-scourge checkpoint): gained `--macro` and `--tag`.
  - `load_index_features()` loads `data/dxy.csv` (price → pct-change) and
    `data/us10y.csv` (^TNX yield → level-diff; pct_change is meaningless
    across the 2020 sign flip), emitting trailing-only `rv5/rv20/mom5/
    mom20/chg20` features ffilled on the master date index.
  - `macro_feature_sets()` derives `AB_combined_dxy` and
    `AB_combined_dxy_us10y` (usd leg) / `AB_thb_combined_dxy[_us10y]`
    (thb leg) without mutating `FEATURE_SETS` — non-`--macro` runs are
    bit-identical to production.
  - `--tag` suffixes every output/prediction/report name so variant runs
    never touch the production `jump_hazard_*` series.
- Eval was run on the tony-dell exec checkout (`~/CascadeProjects/chaba`,
  data dir with `dxy.csv`/`us10y.csv` from `live/fetch_global_indexes.py`)
  with monthly walk-forward OOS, per the lab's existing harness.
- Results report: `docs/reports/2026-12-15-gold-jump-hazard-dxy-macro.md`
  (commit `cff70247123`).

## Result — documented negative (per card's honest-negative clause)

DXY's daily-return correlation (R² 0.170 → 0.205 on the USD/THB leg)
does **not** translate into jump-hazard skill:

- USD leg: LR top-decile lift moves ±0.1–0.3 with Brier consistently
  worse; HGB flat. Nothing beats baseline on both metrics.
- THB leg: primary h1 LR combo gets worse on both metrics with dxy
  (lift 3.634→3.407, Brier 0.027079→0.027853) and worse still with us10y.
- Sanity: baseline `AB_combined` inside the variant run reproduces the
  2026-12-15 production report to 3 decimals — variant machinery does
  not perturb the baseline.

**Verdict: do not promote** the `_dxy` sets into production feature
sets. Keep `--macro`/`--tag` as the research path if richer macro
history (intraday DXY, real yields) justifies a revisit. Production
gold watch/advisor outputs untouched (research variant only).

## How to verify

- `git show cff70247123` — full eval tables and verdict.
- `git show 83d00243fa8 -- experiments/gold-thb-usd-causality/research/jump_hazard.py`
  — the `--macro`/`--tag` implementation.
- `python3 -m py_compile experiments/gold-thb-usd-causality/research/jump_hazard.py`
  (verified clean this session).
- Reproduce: on tony-dell exec checkout,
  `.venv/bin/python research/jump_hazard.py --macro --tag dxy --sets
  AB_combined,AB_combined_dxy,AB_combined_dxy_us10y` (and `--leg thb`
  variant) against the data dir containing `dxy.csv`/`us10y.csv`.

## Commits on this branch

- `83d00243fa8` — jump_hazard.py `--macro`/`--tag` variant (prior session)
- `cff70247123` — eval report `docs/reports/2026-12-15-gold-jump-hazard-dxy-macro.md`

Working tree clean; nothing further to commit this run.

lessons:
- Dispatch exit=1 crashes can happen AFTER work is committed — on retry,
  check `git log`/`git show` on the branch first; the deliverable may
  already be landed and the run only needs verification + outcome doc.
- jump_hazard variant pattern: `--macro` injects `AB_*_dxy[_us10y]` sets
  via `macro_feature_sets()` (no FEATURE_SETS mutation) + `--tag` for
  output isolation — reusable for future feature-variant evals.
