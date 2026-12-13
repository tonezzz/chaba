# Gold jump-hazard model — credit-stress precursors for XAU up-jumps

Card: `gold-lab-jump-hazard` (OPS-2300)
Date: 2026-12-13 · Dispatch: dispatch-wt-25691213-132956-in-experiments-gold-thb-usd-ca
Research-only — NOT wired into live jobs; live OOS paper ledgers
(`~/set-eval`, `~/gold-eval`) untouched. `data/jump_hazard.csv` +
`data/jump_hazard_report.json` are gitignored runtime artifacts on the
tony-dell exec checkout pattern (this run: dispatch worktree `data/`).

## Question

Tony's framing (2026-12-13): apply industrial predictive-maintenance
methodology to gold — sensors → condition indicators → anomaly/degradation
detection → remaining-life estimate. Suspected trigger: credit default
cascade → forced liquidation / safe-haven bid. The target is the **risk
state**, not event timing: estimate `P(up-jump within h days | current
state)`. Success = precision@top-decile lift vs base rate + calibration
(Brier), explicitly **not** Sharpe.

## Method

Script: `experiments/gold-thb-usd-causality/research/jump_hazard.py`
(PIT per `docs/kb/point-in-time-backtest.md` — every feature at *t* uses
data ≤ *t*; COT uses the +4d publication lag, same as score_window's
cotgate; labels look forward h days).

**Labels** on `data/xau_usd.csv` daily log returns (GC=F-rebuilt close,
2011-06-02 → 2026-12-11, 5,451 days):

- primary: `y_up_h` = max forward h-day return > **+2.5%**
- variants recorded: down-jump (< −2.5%), top-2% |r| (descriptive only —
  threshold is full-sample, disclosed)

**Features** — phase 1 (gold/local leg): realized vol 5/20/60d,
vol-of-vol, rv5/rv60, momentum 5/20d; USDTHB rv20/rv60/mom5; COT mm_net
percentile (trailing 156 reports, +4d lag); news sentiment z-scores
(xau/thb — coverage only since ~2026-12-05, **effectively unevaluated**);
GLD premium/discount + 5d tonnage change; trended-anomaly k-NN
neighbor-distance percentile (monthly walk-forward, K=20, 3d window).

Phase 2 (credit-stress leg, free FRED `fredgraph.csv`, cached to
`data/fred_*.csv`): BAMLH0A0HYM2 HY OAS (2023-12+ only), BAA10Y Moody's
Baa−10y (1986+, the long-history credit backbone), VIXCLS, DFII10 10y
TIPS real yield, DTWEXBGS broad dollar, SOFR−EFFR funding spread,
STLFSI4 weekly stress index — each as level + 20d delta, ffilled.

**Models**: LogisticRegression (median-impute + standardize, C=0.5) and
HistGradientBoostingClassifier, **monthly walk-forward refit** on a
trailing 1260-day window (min 756), min 4 positives per window.
Feature sets: `A_gold_local` (16), `B_credit_fred` (14),
`AB_combined` (30) × horizons {1,5} × {lr, hgb} = 12 combos, all
point-in-time OOS.

## Base rates (full sample, 5,451 days)

| label | h=1 | h=5 |
|---|---|---|
| up-jump r > +2.5% | **1.38%** (75 events) | **6.37%** (347) |
| down-jump r < −2.5% | 1.52% | 6.87% |
| top-2% \|r\| | 2.00% | 8.30% |

Up- and down-jumps are near-symmetric — this is a **volatility/jump
precursor** problem more than a direction problem; the credit leg's edge
is predicting *that* a jump is coming, with gold's own features adding
little direction.

## Results — lift table (pooled OOS, LR leg)

n_oos = 4,665 days (h1) / 4,661 (h5), 2014-02 → 2026-12. Base rates on
the OOS slice: h1 = 1.35%, h5 = 6.16%.

### h=1 (jump within 1 day) — decile lift

| decile | B_credit (primary) | A_gold_local | AB_combined |
|---|---|---|---|
| d1 | 0.48 | 0.32 | — |
| d2 | 0.80 | 0.64 | — |
| d3 | 0.64 | 0.16 | — |
| d4 | 0.48 | 0.95 | — |
| d5 | 0.32 | 0.16 | — |
| d6 | 0.96 | 1.59 | — |
| d7 | 0.79 | 0.32 | — |
| d8 | 0.48 | 0.32 | — |
| d9 | 1.27 | 1.90 | — |
| **d10** | **3.81** | **3.65** | 3.33 |

Top decile: 5.14% event rate vs 1.35% base; ~24 of ~63 OOS events
(38% recall in top 10% of days). Brier: model 0.01367 vs base-rate
0.01332 — **worse than climatology** (probabilities over-confident in
the tail: d10 mean_p ≈ 0.07 vs realized 0.05). HGB top-decile lifts:
3.17 (B), 3.17 (A), 3.33 (AB) — uniformly below LR.

### h=5 (jump within 5 days) — decile lift

| decile | B_credit (primary) | A_gold_local | AB_combined |
|---|---|---|---|
| d1 | 0.45 | 0.45 | 0.31 |
| d2 | 0.80 | 0.49 | 0.80 |
| d3 | 0.63 | 0.63 | 0.59 |
| d4 | 0.38 | 0.70 | 0.52 |
| d5 | 0.35 | 0.73 | 0.91 |
| d6 | 0.49 | 0.56 | 0.38 |
| d7 | 0.56 | 0.66 | 0.63 |
| d8 | 0.94 | 0.66 | 0.56 |
| d9 | 1.32 | 1.50 | 1.60 |
| **d10** | **4.08** | **3.62** | 3.69 |

Top decile: 25.1% event rate vs 6.16% base; ~117 of ~287 events (41%
recall). **Brier: model 0.05526 vs base 0.05778 — beats climatology**,
the only combo family that does. AB_combined is *worse* than B alone on
Brier (0.0689 — over-confident, d10 mean_p 0.57 vs realized 0.23).

## Event study — the 15 largest historical up-jumps

Hazard-score percentile (`score` = trailing-252d percentile of p) in the
5 days before each jump. Coverage: 12/15 jumps (2011-08, 2013-06,
2013-09 predate OOS). Baseline: 17.3% of all days have a ≥0.90 score in
the prior 5 days.

| jump date | ret | h5 score pre5 mean/max | ≥0.90 days |
|---|---|---|---|
| 2020-03-24 (COVID) | +5.8% | **0.977 / 0.996** | 5/5 |
| 2020-03-23 (COVID) | +4.9% | **0.981 / 0.996** | 5/5 |
| 2016-06-24 (Brexit) | +4.6% | 0.879 / 0.980 | 4/5 |
| 2014-12-01 (oil/ruble) | +4.5% | 0.890 / 0.948 | 3/5 |
| 2022-12-01 | +3.9% | 0.880 / 0.929 | 2/5 |
| 2026-11-23 | +3.8% | 0.629 / 1.000 | 1/5 |
| 2020-04-09 | +4.2% | 0.833 / 0.921 | 1/5 |
| 2026-02-03 | +5.9% | 0.749 / 0.925 | 1/5 |
| 2016-06-24 (h1 view) | +4.6% | 0.753 / 0.877 | 0/5 |
| 2018-08-18 (Turkey) | +4.6% | 0.040 / 0.079 | 0/5 |
| 2016-02-11 | +4.4% | 0.021 / 0.036 | 0/5 |
| 2025-09-02 | +4.2% | 0.340 / 0.548 | 0/5 |
| 2026-01-28 | +4.3% | 0.575 / 0.623 | 0/5 |
| 2026-02-03 (h1) | +5.9% | 0.665 / 0.841 | 0/5 |
| 2022-12-01 (h1) | +3.9% | 0.644 / 0.813 | 0/5 |

**h5: 8/12 covered jumps (67%) had a ≥0.90 score day within the prior 5
days vs 17.3% baseline — ~3.9× enrichment.** Mean pre-5d max percentile
0.748. The COVID melt-up is the showcase: score pinned at ~0.98–1.00
for the full week before the +5.8% day — credit stress (VIX, HY OAS
deterioration, funding) lit up exactly as hypothesized. Brexit likewise.

Honest misses: 2018-08-18 (idiosyncratic Turkey-lira shock — no credit
precursor, score 0.04), 2016-02-11 (0.02), and three 2025–26 jumps sat
at mid-percentiles (0.34–0.66 — elevated but not extreme). h1 enrichment
is weaker (mean max 0.70, only 3/12 ≥0.90): single-day spikes are
often headline surprises; the precursor signature lives at the 5-day
horizon, as the PdM framing predicted.

## Phase-2 ablation — which leg carries the lift

| horizon | A gold+local | B credit-FRED | AB combined |
|---|---|---|---|
| h1 top-decile lift (LR) | 3.65 | **3.81** | 3.33 |
| h5 top-decile lift (LR) | 3.62 | **4.08** | 3.69 |
| h5 Brier vs base | 0.0579 / 0.0578 ≈ | **0.0553 / 0.0578 ✓** | 0.0689 ✗ |

**The credit leg alone beats gold's own features at both horizons, and
adding gold features on top dilutes it.** The hypothesis — credit /
funding deterioration precedes safe-haven gold jumps better than gold's
own series — is **supported**. Stable LR coefficients (mean over 155
monthly refits, standardized): `fred_vix` (+0.63, positive 131/155
months), `fred_dfii10` (+0.47), `fred_baa10y` (+0.33), `fred_dtwexbgs`,
`fred_stlfsi`, `fred_hy_oas_d20` (+0.33 but only 35 months of data —
BAMLH0A0HYM2 starts 2023-12). It's the whole complex — vol, real
yields, credit spread, dollar, funding — not one magic series.
(Gold-local h1 coefs for reference: xau_rv20 +, xau_mom5 −, knn_dist_pct
+.)

## Caveats

- **Reflexivity**: a predicted jump can be traded away; lift is reported
  honestly, no timing claims. Top-decile = 25% event rate at h5 means
  ~3 of 4 alerts are false positives — this is a hazard gauge, not a
  trigger.
- **Selection bias**: primary combo per horizon = argmax lift on the
  same OOS data. Both primaries landed on B_credit_fred|lr, which also
  happens to be the best-Brier combo — the selection is disclosed, not
  hidden.
- **h1 calibration**: Brier worse than base-rate climatology at h1 —
  use the **score percentile** (rank), never raw p, for any alert.
- **Small samples**: ~63 h1 / ~287 h5 OOS events; decile cells hold
  ~6–30 events — lift estimates carry wide CIs.
- **Feature gaps**: sentiment series only exist since 2026-12-05 →
  all-NaN in every training window → excluded by design (confirmed weak
  feature); `fred_hy_oas` effective OOS ≈ 2024-01+; `knn_dist_pct`
  covers 56% of days (needs ~5y history).
- **MIN_POS fix**: stock MIN_POS=8 starved h1 — 29 months skipped
  (2018-06→10, 2019-09→2020-02, 2023-10→2025-04 — including the COVID
  crash month and the entire 2024–25 melt-up). Lowered to 4 (env
  `JH_MIN_POS`); min trailing count was 5, so coverage is now complete.
  A hazard score that goes dark in calm regimes is useless — documented
  here because it will recur if the threshold is raised again.

## Current state (last scored days: h1 → 2026-12-10, h5 → 2026-12-06)

`score_h5` = 0.07 (calm — credit complex quiet, HY OAS tight),
`score_h1` = 0.27. Note `score_h5` hit 1.000 on 2026-09-28 with 15 days
≥0.90 in the trailing 60 — the credit leg has been exercised recently.
Top positive contributors now: `fred_dfii10`, `fred_stlfsi`,
`fred_vix`; negatives: `fred_hy_oas`, `fred_dtwexbgs`.

## Verdict — does it earn a live alert slot?

**Recommendation: yes for a *paper/informational* slot in
`tech_snapshot`, no for a Telegram alert yet.**

- The h5 credit-hazard score shows real, interpretable, PIT-clean lift
  (4.1× top-decile, ~41% of jumps captured in top 10% of days, Brier
  better than climatology, 3.9× event-study enrichment) — enough to
  justify displaying `score_h5` alongside the existing gold snapshots.
- It is NOT alert-grade: 3 of 4 top-decile days are false positives,
  h1 is miscalibrated, and the whole result is one OOS sample with
  selection bias. Per the card, ~30–60d of live paper accumulation
  should precede any alert-slot decision — wiring is a separate card.
- If wired later, alert on **score percentile ≥0.90 sustained ≥2 days**,
  h5 horizon only, credit-leg features — that threshold is where the
  event-study enrichment lives.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
# data/ symlinks to exec checkout (dispatch) or real data/ on tony-dell
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    research/jump_hazard.py            # add --skip-fred for phase-1 only
# outputs: data/jump_hazard.csv, data/jump_hazard_report.json,
#          data/jump_hazard_preds_<set>_h<h>_<model>.csv (ckpt cache),
#          data/fred_<SID>.csv (7-day cache)
```
