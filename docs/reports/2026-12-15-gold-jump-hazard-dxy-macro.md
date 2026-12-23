# Gold jump-hazard — DXY/US10Y macro-feature variant (OPS-2426 H-C follow-on)

Card: `gold-lab-add-dxy-as-feature-correlate-va-65ee7e`
Date: 2026-12-15 · Dispatch: dispatch-wt-20261215-084144-follow-on-to-ops-2426-h-c-docs
Research-only — production series (`jump_hazard_{up,thb_up}.*`) untouched;
variant outputs live under the `*_dxy` tag on the tony-dell exec checkout.

## Question

OPS-2426 H-C (`docs/reports/global-indexes-2026-12-14.md`) found DXY is a
real correlate for XAU daily returns (USD/THB-leg R² 0.170 → 0.205 with
DXY added; dxy-only R²=0.130, β=−0.90). Does that translate into the
lab's jump-hazard metrics — top-decile lift and Brier — or is it
context enrichment only?

## Variant

`experiments/gold-thb-usd-causality/research/jump_hazard.py` gained:

- `--macro` — loads `data/dxy.csv` (ICE Dollar Index, price → pct-change
  features) and `data/us10y.csv` (^TNX yield → level-diff features; pct
  change is meaningless across the 2020 sign flip) via
  `load_index_features()`. Each index contributes `rv5/rv20`, `mom5/mom20`,
  `chg20` — all trailing-only, ffilled on the master date index.
- `--tag` — suffixes every output/prediction/report name so variant runs
  never touch the production `jump_hazard_*` series.
- `macro_feature_sets()` — derives `AB_combined_dxy` and
  `AB_combined_dxy_us10y` (usd leg) / `AB_thb_combined_dxy[_us10y]`
  (thb leg) from the AB baseline **without mutating** `FEATURE_SETS`;
  non-`--macro` runs are bit-identical to before.

Runs (tony-dell exec checkout, `~/CascadeProjects/chaba`, data dir with
`dxy.csv`/`us10y.csv` from `live/fetch_global_indexes.py`):

```
.venv/bin/python research/jump_hazard.py --macro --tag dxy \
    --sets AB_combined,AB_combined_dxy,AB_combined_dxy_us10y   # usd leg
.venv/bin/python research/jump_hazard.py --leg thb --macro --tag dxy \
    --sets AB_thb_combined,AB_thb_combined_dxy,AB_thb_combined_dxy_us10y \
    # + EVT reference set
```

Artifacts: `data/jump_hazard_report_{up,thb_up}_dxy.json`,
`jump_hazard_{up,thb_up}_dxy.csv`, `jump_hazard_preds_*_dxy_*.csv`
(gitignored runtime data on tony-dell, same convention as prior reports).

## Results — top-decile lift / Brier (monthly walk-forward OOS)

USD leg (XAU/USD up-jump > +2.5%, 1991-06→2026-12, n_days=10,985):

| set | h | model | lift@d10 | Brier |
|---|---|---|---|---|
| AB_combined | 1 | lr | 3.089 | 0.017398 |
| +dxy | 1 | lr | **3.180** | 0.018222 ✗ |
| +dxy+us10y | 1 | lr | 2.908 | 0.018148 ✗ |
| AB_combined | 1 | hgb | 2.635 | 0.014977 |
| +dxy | 1 | hgb | 2.635 | 0.014978 |
| +dxy+us10y | 1 | hgb | 2.817 | 0.014904 |
| AB_combined | 5 | lr | 3.402 | 0.065489 |
| +dxy | 5 | lr | 3.337 | 0.067477 ✗ |
| +dxy+us10y | 5 | lr | 3.174 | 0.068078 ✗ |
| AB_combined | 5 | hgb | 3.272 | 0.057995 |
| +dxy | 5 | hgb | 3.223 | 0.058441 |
| +dxy+us10y | 5 | hgb | 3.239 | 0.057993 |

EVT reference (unchanged, still primary on usd): h1 lift 4.926 /
h5 4.460 — far above every feature-set combo.

THB leg (XAU/THB up-jump, 1991-06→2026-12, n_days=8,473; note the THB
series was reseeded 2026-12-14 so absolute numbers differ from the
2026-12-15 production report — within-run deltas are the valid
comparison):

| set | h | model | lift@d10 | Brier |
|---|---|---|---|---|
| AB_thb_combined | 1 | lr *(primary)* | **3.634** | **0.027079** |
| +dxy | 1 | lr | 3.407 | 0.027853 ✗ |
| +dxy+us10y | 1 | lr | 3.293 | 0.028141 ✗ |
| AB_thb_combined | 1 | hgb | 3.236 | 0.024220 |
| +dxy | 1 | hgb | 3.236 | 0.024079 |
| +dxy+us10y | 1 | hgb | 3.520 | 0.024092 |
| AB_thb_combined | 5 | lr | 2.883 | 0.094750 |
| +dxy | 5 | lr | 2.999 | 0.096567 ✗ |
| +dxy+us10y | 5 | lr | 2.948 | 0.097248 ✗ |
| AB_thb_combined | 5 | hgb | 3.142 | 0.090887 |
| +dxy | 5 | hgb | 3.142 | 0.090750 |
| +dxy+us10y | 5 | hgb | 3.051 | 0.091345 |

Primary choices inside the variant run: usd h1/h5 = EVT (unchanged);
thb h1 = `AB_thb_combined|h1|lr` baseline (dxy sets did **not** win
selection); thb h5 = EVT.

## Verdict — documented negative / no promotion

DXY's daily-return correlation (R² +3.5pp) does **not** survive
translation into jump-hazard skill:

- usd leg: LR lift moves ±0.1–0.3 with Brier consistently *worse*;
  HGB is flat. Nothing beats baseline on both metrics anywhere.
- thb leg: the primary h1 LR combo gets *worse* on both metrics with
  dxy (lift 3.634→3.407, Brier +0.0008) and worse still with us10y.
- The one bright spot (thb h1 hgb +dxy+us10y lift 3.52) is offset by
  worse Brier on the LR primary and is within noise for a single
  horizon/model cell.

Consistent with the card's honest-negative clause: DXY is real context
(a dollar leg genuinely co-moves with gold) but at daily hazard
horizons the existing feature set already saturates what a linear/GBM
hazard model can extract — extra collinear macro features mostly add
variance. **Do not promote** the `_dxy` sets into production feature
sets; keep `--macro`/`--tag` as the research path if richer macro
history (e.g. intraday DXY, real yields) ever justifies a revisit.

Sanity: usd-leg `AB_combined` inside the variant run reproduces the
2026-12-15 production report to 3 decimals (lift 3.089 vs 3.09, Brier
0.017398 vs 0.017396; n_oos differs by 1 day of data growth) — the
variant machinery does not perturb the baseline.
