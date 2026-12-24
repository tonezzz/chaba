# VI mid-cap tier recalibration eval (2026-12-25)

Card `vi-score-recalibrate-phase-0-absolute-sc-e87e5a` spec steps (2)-(3). Tier-normalizes the absolute Phase-0 score per (score-date x liquidity-tier) cross-section and re-runs the rule-faithful tier-split replay + quintile spreads on the committed `--thai 150` obs (`vi-backtest-midcap150-2026-12-14.json`).

Variants: `v1` absolute score (neutral owner), `tierpct-comp` (per-component within-tier percentile, spec weights), `tierpct-total` (within-tier percentile of the v1 total). Rank-score column = obs['score'] (vi-backtest composite, untouched).

## Spec bar

mid70 quintile spread > 0 AND gate-pick fwd_3 > universe mean — evaluated per variant below.

## Gate pass rates (obs share)

| subset | v1 | tierpct-comp | tierpct-total |
|---|---|---|---|
| core80 | 0.066 (score~51.441) | 0.0573 (score~50.0) | 0.0784 (score~50.0) |
| mid70 | 0.0709 (score~54.949) | 0.0598 (score~50.0) | 0.0752 (score~50.0) |
| all150 | 0.0683 (score~53.052) | 0.0585 (score~50.0) | 0.0769 (score~50.0) |

## Replay (rule-faithful, neutral owner)

| subset/variant | total_ret | excess | sel_fwd_3 | bench_3 | gate-dates sel/bench | sel_fwd3 core80 | sel_fwd3 mid70 | mean_n_gated |
|---|---|---|---|---|---|---|---|---|
| core80/v1 | +0.585 | +0.321 | +0.0327 | +0.0184 | +0.0426/+0.0359 (n=12) | +0.0308 | +0.0000 | 5.1 |
| core80/tierpct-comp | +0.508 | +0.244 | +0.0313 | +0.0184 | +0.0251/-0.0021 (n=9) | +0.0343 | +0.0000 | 4.4 |
| core80/tierpct-total | +0.634 | +0.370 | +0.0342 | +0.0184 | +0.0142/-0.0080 (n=14) | +0.0538 | +0.0000 | 6.0 |
| mid70/v1 | -0.052 | -0.115 | +0.0048 | +0.0086 | -0.0055/+0.0155 (n=10) | +0.0000 | +0.0129 | 4.6 |
| mid70/tierpct-comp | -0.246 | -0.309 | -0.0096 | +0.0086 | -0.0331/+0.0007 (n=7) | +0.0000 | -0.0010 | 3.9 |
| mid70/tierpct-total | -0.155 | -0.218 | -0.0037 | +0.0086 | -0.0238/-0.0160 (n=13) | +0.0000 | +0.0113 | 4.9 |
| all150/v1 | +0.185 | +0.014 | +0.0157 | +0.0139 | +0.0164/+0.0178 (n=14) | +0.0393 | +0.0024 | 9.7 |
| all150/tierpct-comp | +0.516 | +0.346 | +0.0324 | +0.0139 | +0.0324/+0.0139 (n=17) | +0.0333 | +0.0008 | 8.3 |
| all150/tierpct-total | +0.360 | +0.189 | +0.0243 | +0.0139 | +0.0243/+0.0139 (n=17) | +0.0270 | -0.0047 | 10.9 |

## Quintile spreads (top-bottom mean fwd return)

| subset | score | 3m | 6m | 12m |
|---|---|---|---|---|
| core80 | rank | +0.0176 | +0.0609 | +0.0892 |
| core80 | v1 | +0.0110 | +0.0329 | +0.0361 |
| core80 | tierpct-comp | +0.0174 | +0.0476 | +0.0618 |
| core80 | tierpct-total | +0.0110 | +0.0329 | +0.0361 |
| mid70 | rank | -0.0187 | -0.0275 | -0.0446 |
| mid70 | v1 | -0.0307 | -0.0534 | -0.0582 |
| mid70 | tierpct-comp | -0.0395 | -0.0478 | -0.0695 |
| mid70 | tierpct-total | -0.0307 | -0.0534 | -0.0582 |
| all150 | rank | -0.0018 | +0.0185 | +0.0248 |
| all150 | v1 | -0.0132 | -0.0012 | +0.0017 |
| all150 | tierpct-comp | -0.0173 | -0.0100 | -0.0123 |
| all150 | tierpct-total | -0.0092 | -0.0049 | -0.0095 |

## Verdict vs spec bar

Bar: mid70 quintile spread > 0 AND gate-pick fwd_3 > universe mean. Quintile spreads are negative for mid70 under EVERY score (rank, v1, both tier-normalized variants) at all horizons — tier-normalization cannot create within-tier return dispersion the components don't carry (mid70 component ICs ~0 per the 2026-12-25 saturation diagnosis). Mid70-only gate-pick fwd_3 also stays below the mid70 universe mean under every variant (see table). In the all150 book mid70 gate-passers earn ~breakeven (+0.0008/qtr tierpct-comp, n=70) — they stop being net-negative but add nothing; the book's edge still comes from core80 names. BAR NOT MET -> mid-cap expansion stays closed (wontfix); keep universe ~top-80-100.

## Caveats

- owners={} -> ins_s=0.3 neutral; the committed real-owner replay (docs/reports/vi-replay-midcap-*-2026-12-14.json) reads ~2pp higher gate rates. Variant comparisons are internally consistent.
- Obs are PIT-frozen: score dates end 2026-09-30, annual-fundamentals lag already satisfied; the last date's fwd_3 is still unmatured (145 obs). A fresh vi-backtest fetch today would reproduce these obs.
- tierpct gate>=60 now means 'top ~40% within tier' — the recalibration intentionally re-bases the threshold onto a comparable scale; disclosed, not hidden.
- Single 2022-06..2026-09 window; survivorship bias unchanged from the 2026-12-14 audit.

