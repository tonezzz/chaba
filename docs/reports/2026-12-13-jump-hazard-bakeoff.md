# Gold jump-hazard bake-off — LR baseline vs classical / LLM-judge / DL / deep-history

Card: `gold-jump-hazard-bakeoff` (OPS-2300 follow-up)
Date: 2026-12-13 · Dispatch: dispatch-wt-20261213-141055-in-experiments-gold-thb-usd-ca
Research-only — live OOS paper ledgers untouched. All lanes reuse
`research/jump_hazard.py` loaders, labels (up-jump = max fwd h-day ret
> +2.5%, h ∈ {1,5}), monthly walk-forward windows, and metrics
(decile lift, Brier, 15-jump event study) so numbers are comparable.

**Baseline to beat** (`B_credit_fred|lr`, regenerated with
`JH_MIN_POS=4` — reproduces the published report exactly):

| horizon | top-decile lift | Brier (model vs base-rate) | n_oos |
|---|---|---|---|
| h5 | **4.08** | **0.05526** vs 0.05778 ✓ | 4,661 |
| h1 | **3.81** | 0.01367 vs ~0.01332 ✗ | 4,665 |

Scripts: `research/jump_hazard_lane_{a,b,c}.py` (new, this dispatch);
artifacts on tony-dell `~/gold-jump-bakeoff/` (`laneA/`, `laneC/`,
`data-ext/`, `samples.jsonl*`).

## Lane A — classical models (CPU, same OOS windows)

| model | h5 lift | h5 Brier | h1 lift | h1 Brier | verdict |
|---|---|---|---|---|---|
| **evt_vol** (GPD on rv20-standardized residuals) | **4.31** | **0.05324** ✓ | **4.76** | **0.01306** | **BEATS baseline both horizons, both metrics** |
| dthazard (pooled discrete-time logistic) | 3.20 | 0.05534 | 2.68 | 0.01244 | fails lift; coverage n=3.3k |
| cox (Cox PH, time-to-jump) | 0.47 | 0.119 | 1.00 | 0.0179 | fails; sparse coverage n=2.3k |
| evt_uncond (GPD on fwd-max returns) | 3.15 | 0.05725 | 2.57 | 0.01331 | fails lift |
| iforest (credit feature space) | 2.47 | — | 2.85 | — | fails (rank score) |
| lof | 1.84 | — | 1.90 | — | fails |
| hmm_state (3-state vol regime, raw) | 2.71 | — | 3.01 | — | fails |
| hmm_b_lr (B feats + regime probs → LR) | 3.62 | 0.05724 | 3.46 | 0.01324 | fails vs 4.08 |

Notes:
- **evt_vol is the lane's winner and the only classical model beating
  the LR credit leg outright.** It uses *only* gold's own series
  (rv20-standardized daily residuals → GPD tail → `h·P(e > 2.5%/rv20)`)
  — zero credit features — so it is genuinely orthogonal to the credit
  leg. Event study is weaker than baseline (6/12 covered jumps ≥0.90
  vs baseline 8/12) — better aggregate ranking, less extreme on the
  named crashes.
- dthazard lost coverage (many months skipped on the stricter pooled
  positive threshold) and still didn't lift.
- Cox degenerated: most monthly fits skipped (too few uncapped events
  in trailing window); where it scored, no discrimination.
- Unsupervised anomaly scores (IF/LOF/HMM-state) all land ~2–3× lift —
  real but well below supervised credit leg; regime probs added to LR
  *hurt* (3.62 vs 4.08).

## Lane B — LLM judges (/v1/systemone noul + LiteLLM summary)

Sample: 339 stratified days — 200 of the OOS `y_up_h5==1` days (cap)
+ 139 matched controls (±60d, nearest rv20, label 0). Sample base rate
59% positives (enriched — lift is within-sample, not comparable to the
6.2% full-sample base rate). Each day rendered as a natural-language
state summary of the same fields the LR uses (VIX, HY OAS, Baa-10y,
TIPS real yield, dollar, SOFR-EFFR, STLFSI + gold vol/COT context).

| endpoint | backend | n scored | top-decile lift (sample) | vs baseline same days | latency mean | verdict |
|---|---|---|---|---|---|---|
| jevos (idc03:8017, jevos-v5) | openvino | 339/339 | **1.05** (flat deciles) | baseline 1.30 | ~36s | **FAIL — no discrimination** |
| litellm:summary (qwen3:14b via LiteLLM) | ollama | TBD | TBD | TBD | TBD | TBD |
| openjev4b (con01:8777, gemma-3-4b) | torch cpu | TBD | TBD | TBD | ~40s | TBD |
| student1b (tony-omen:8778, gemma-3-1b) | torch cpu | TBD | TBD | TBD | ~40s | TBD |

Backend reality notes: the two small torch endpoints rate-limit hard
(HTTP 429 under ≥6-way concurrency per service); calls run at ~20–45s
each. jevos completed all 339 at ~15–36s/call but its noul scores are
compressed into [0.41, 0.80] with a flat decile table — consistent with
the measured "small models give ordinal buckets, not probabilities"
prior; here even the ordinal ranking carries no lift.

## Lane C — deep learning (CPU torch 2.15, monthly walk-forward, h5)

| model | top-decile lift | Brier | n_oos | verdict |
|---|---|---|---|---|
| cnn1d (60d return windows → 1D CNN) | 1.50 | 0.0594 | 4,661 | **FAIL** |
| gaf_cnn (30d → 32×32 GASF → 2D CNN) | 2.71 | 0.0574 | 4,661 | **FAIL** |
| ae (autoencoder on 14 credit feats, recon-MSE) | 1.73 | n/a (score) | 1,014* | **FAIL** |

\* ae OOS coverage limited to 2024-02→2026-12 (MIN_POS starvation —
calm-regime months skipped); it fails on its covered subset anyway.
The honest prior held: ~287 h5 events is too thin — best DL (GAF CNN)
reaches only 2.7× vs LR's 4.1×, and DL∥LR rank ensembles *dilute*
(rank-avg lift 3.30 for gaf+LR). cnn1d at 1.50 is near-noise; spearman
vs baseline ≈ 0.03.

## Lane D — data extension to 2000-08 (GC=F deep history)

`xau_usd.csv` extended backward with Yahoo GC=F continuous front-month
(2,589 daily bars, 2000-08-30→2011-01-04; Jan–May 2011 from the
blessed `xau_usd_ohlc.csv`). Extended frame: 8,141 return days,
**554 h5 events vs 347 (+60%)**. Pre-2011 contributes 47 single-day
up-jumps incl. the 2008 crisis. Seam caveat: pre-2011-06 rows are
exchange-day closes (no weekend AV prints) — weekend gaps fold into
Monday returns; only 6/47 big pre-2011 up-days are Mondays, so the
distortion is modest but disclosed. FRED legs already reach 1986–2006;
early OOS runs on BAA10Y+VIX+STLFSI only (DFII10 from 2003, DTWEXBGS
from 2006, HY OAS/SOFR much later — imputer handles).

Baseline rerun on the long sample (`B_credit_fred|lr`, same harness):

| slice | n_oos | h5 base rate | h5 lift | h5 Brier (vs base) |
|---|---|---|---|---|
| full ext (2003→2026) | 7,368 | 7.11% | **3.82** | 0.0644 vs 0.0661 ✓ |
| pre-2011-06 only | 1,921 | 9.21% | **4.05** | — |
| post-2011-06 only | 5,447 | 6.37% | 3.57 | — |
| h1 full ext | 7,372 | 1.57% | 3.96 | 0.0181 |

**Verdict: the credit-leg signal replicates on 2.7× more history
including 2008 — lift decays modestly (4.08→3.82 pooled) but does not
collapse; pre-2011 crisis era actually shows equal lift (4.05).** The
small-sample caveat is reduced, not eliminated: +207 h5 OOS events.
Deep-history gold sourcing beyond GC=F (LBMA/kitco/measureprice) was
attempted — stooq is JS-challenge-walled, kitco/measureprice are
JS-rendered; GC=F documented as the free daily source. No fabrication.

## Ensemble

Probability-space mean of baseline LR p and evt_vol p on identical OOS
days (weights swept on the same OOS — selection disclosed):

| mix (LR : evt_vol) | h5 lift | h5 Brier |
|---|---|---|
| 1.0 : 0 (baseline) | 4.08 | 0.05526 |
| 0.7 : 0.3 | 4.64 | **0.05174** |
| 0.5 : 0.5 | 4.52 | 0.05175 |
| 0 : 1.0 (evt_vol) | 4.31 | 0.05324 |

Rank-average ensembles are NOT probabilities (Brier ~0.28 — do not
use); probability mean is the right combiner. evt_vol is the only
lane-A leg that adds orthogonal lift — it sees gold's own vol tail,
the LR sees the credit complex; their union captures both the
vol-clustering and credit-stress precursors.

## Verdict

- **Displaces?** No single lane displaces `B_credit_fred|lr` — but
  **evt_vol beats it head-to-head on both horizons and both metrics**
  (h5 4.31/0.0532, h1 4.76/0.0131) using only gold's own returns.
- **Ensembles?** Yes — LR+evt_vol probability mean reaches h5 lift
  ~4.5–4.6 with Brier ~0.052, the best calibrated score in the bake-off.
  Recommend adopting as the primary hazard score (still paper/
  informational tier per the parent card's reflexivity caveat).
- LLM judges: jevos flat; small-model endpoints TBD (see Lane B).
- DL: fails as predicted by the thin-sample prior.
- Data extension: works, replicates, should become the default training
  frame for future hazard work (+60% events).

## Reproduce

```bash
# on tony-dell exec checkout, scratch dir ~/gold-jump-bakeoff/
.venv/bin/python research/jump_hazard.py --data ~/gold-jump-bakeoff/data          # baseline (JH_MIN_POS=4)
.venv/bin/python research/jump_hazard_lane_a.py --data ~/gold-jump-bakeoff/data --out ~/gold-jump-bakeoff/laneA
~/gold-jump-bakeoff/venv-dl/bin/python research/jump_hazard_lane_c.py --data ~/gold-jump-bakeoff/data --out ~/gold-jump-bakeoff/laneC
.venv/bin/python research/jump_hazard.py --data ~/gold-jump-bakeoff/data-ext      # lane D long sample
.venv/bin/python research/jump_hazard_lane_b.py sample|run|score ...               # lane B
```
