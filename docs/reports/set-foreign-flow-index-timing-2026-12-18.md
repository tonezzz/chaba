# SET foreign-flow index timing — lead-lag, thresholds, regime6m overlay

**Date:** 2026-12-18 · **Card:** foreign-flow-signal-on-set-do-net-buys-s-b67e07 (OPS-2625)
**Sibling reports (same data, ran earlier today):**
`set-foreign-flow-2026-12-18.md` (lab-set-foreign-flow-signal —
cross-sectional sector baskets) and `set-foreign-flow-rotation-2026-12-18.md`
(lab-flow-rotation-overlay). This card was the deferred **index-level /
monthly-alignment** piece: absolute index returns, lead-lag direction,
decile thresholds, regime6m-gate interaction, and a veto-overlay spec on
sector-mom12.

**Script:** `experiments/gold-thb-usd-causality/research/set_foreign_flow_index.py`
(placebo B=300 circular flow-shift, seed 11). **Artifacts:**
`experiments/gold-thb-usd-causality/data/set_flow_index_*.csv`,
`set_flow_regime6m*.csv`, `set_flow_mom12_veto.{json,csv}` (gitignored data dir).

## Data

| Series | Coverage | Obs |
|---|---|---|
| `set-foreign-trade.csv` monthly foreign buy/sell (M฿) | 1995-01 → 2026-11 | 383 months, gap-free |
| SET index (`set.csv`) | 2000-02 → 2026-11 monthly returns | 322 |
| SET50 (`set50.csv`) | 2001-10 → 2026-11 | 287 |
| SET100 (`set100.csv`) | 2005-12 → 2026-11 | 252 |
| sector-mom12 paper ledger (`~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv`, copied to `data/`) | 2007-01 → 2026-11 rebalance months | 239 rows, 137 invested |

Alignment is **publication-honest** (`pub` lag, primary per the OPS-0128
convention): month-t flow publishes ~weeks into t+1, so a month-end
decision at end of t+1 earns month t+2 — i.e. feature at flow-month i
predicts return at i+2. `opt` lag (i→i+1) is shown for reference only.
Trailing incomplete month (2026-12, data ends 12-17) dropped.

## T1 — Lead-lag: flow does NOT lead index returns; it coincides and mildly chases

Pearson corr(feature_t, index_ret_{t+k}), SET (n≈321), k>0 = flow leads:

| feature | k=-2 | k=-1 | k=0 | k=+1 | k=+2 | k=+3 |
|---|---|---|---|---|---|---|
| net_int | — | +0.10 | **+0.56** | +0.04 | +0.05 | +0.07 |
| mom3 | +0.35 | +0.35 | +0.32 | +0.08 | +0.07 | +0.04 |
| fz12 | — | +0.02 | **+0.55** | +0.04 | +0.09 | +0.08 |
| fz24 | — | +0.07 | **+0.56** | +0.03 | +0.08 | +0.07 |

Same shape on SET50/SET100 (k=0: 0.51–0.58). Circular-shift placebo
(B=300): all k≤0 cells pctile 0.000; forward k=+1..+3 cells for
mom3/net_int also pctile 0.000 but with tiny effect sizes (|r| ≤ 0.12).

**The forward correlations are not flow information.** Incremental OLS —
`ret_{t+2} ~ ret_{t+1} + ret_t + flow_t` (pub alignment) — leaves every
flow coefficient insignificant (|t| ≤ 1.5 on all three indexes; e.g.
SET fz24 t=1.50, SET100 ni t=0.91). The univariate forward correlation
is fully explained by return autocorrelation: flow_t correlates 0.56
with ret_t, and ret_t propagates into ret_{t+1..t+3}. **Answer to the
card's question: flow chases/coincides with returns; it does not lead
them at monthly frequency.** mom3's strong k<0 correlations (0.35)
confirm foreign flow momentum ≈ past-return momentum — trend-chasing,
not front-running.

## T2 — Threshold/decile tests on absolute index returns

24 cells (4 features × 3 indexes × 2 lags), decile → forward return,
spread = D10−D1 vs shifted-flow placebo:

- Best `pub` cell: **SET100 mom3, p_beat < 0.003** — but the decile
  profile is non-monotone (+0.4%, −2.3%, +2.2%, +0.6% across D1..D10) —
  a noise-shaped pattern, one cell out of 24. Discount.
- Everything else `pub`: p_beat 0.09–0.50. `opt` lag best
  (SET net_int p<0.0001) is the unrealistic alignment.
- Card's literal asks — "3-month cumulative net outflow → forward
  returns" (mom3 bottom decile) and "extreme decile → next-month return":
  **no reliable sign at index level.** Consistent with the sibling's
  index-level NULL.

## T3 — regime6m gate × flow (index level)

2×2 cells on SET, `pub` lag (regime = SET trailing-6m > 0 known at
decision month-end):

| regime | flow fz24 | n | mean fwd ret | up-rate |
|---|---|---|---|---|
| up | pos | 113 | +0.83%/mo | 58% |
| up | neg | 72 | +0.53%/mo | 60% |
| down | pos | 58 | **+1.49%/mo** | 55% |
| down | neg | 78 | **−0.32%/mo** | 54% |

OLS `ret ~ regime + fz24 + regime×fz24` on SET: fz24 t=+2.41,
interaction t=−2.03 → flow's positive effect is concentrated in
**down** regimes (dip-buying marks rebounds). **But it does not
replicate**: SET50 interaction t=−1.06, SET100 t=−0.37 (both n.s.).
Treat as SET-specific/suggestive, not a gate input — and note the
sector-mom12 strategy is already flat in down regimes, so this cell is
unusable by the gated book anyway (a re-entry overlay would need new
ledger runs; flagged as follow-up, not spec'd).

## T4 — Flow-confirmation veto on the real sector-mom12 ledger

Counterfactual on `ledger_sector_sector-mom12_mom12_regime6m.csv`
(239 months, mark-only sector weights, COST 0.15%×|dw|). Knowable flow
at rebalance month-end M = flow month **M−1** (pub-lag honest).
Baseline reconstruction reproduces ledger `eq` to 3e-5 (CSV rounding).

| variant (veto → force flat for earn month) | total_ret | CAGR | Sharpe | maxDD | vetoed inv. months | vetoed mean | kept mean | Δtotal | ΔSharpe | placebo p (Δtot / Δsh) |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline (regime6m only) | 3.58× | 7.9% | 0.548 | −44.1% | — | — | +1.39%/mo (all inv.) | — | — | — |
| V1 fz24 < −1.0 | 3.61× | 8.0% | 0.562 | −39.3% | 10 | +0.01%/mo | +1.50%/mo | +0.03 | +0.014 | 0.06 / 0.18 |
| V2 mom3 < 0 | 2.26× | 6.1% | 0.585 | −22.6% | 67 | +0.78%/mo | +1.98%/mo | **−1.33** | +0.037 | 0.00 / 0.00 |
| **V3 net_int ≤ 0** | **3.98×** | **8.4%** | **0.711** | **−24.9%** | **61** | **+0.05%/mo** | **+2.47%/mo** | **+0.39** | **+0.163** | **0.00 / 0.00** |

- **V3 is the card's hypothesized overlay and it works in-sample:**
  invest only when the knowable monthly foreign net intensity is
  positive. Vetoed months earned ≈ 0 (61 months in ~28 episodes, runs
  up to 15 rows — properly clustered); kept months earned +2.47%/mo vs
  +1.39% unconditional. Circular-shift placebo: real Δtotal +0.39 and
  ΔSharpe +0.16 vs null means −2.61 / −0.21 (0/300 draws beat real) —
  the *timing* of flow, not its marginal distribution, carries the
  edge. Survives Bonferroni over the 3-variant family.
- **Era robustness:** pre-2017 vetoed +1.06% vs kept +3.24%/mo;
  post-2017 vetoed −0.80% vs kept +1.14%/mo — separation holds in both
  halves (post-2017 kept-month edge is thinner).
- **Not just price momentum:** among the 137 invested months,
  corr(flow, SET trail-3m) = 0.23. 2×2 (trail3 sign × flow sign):
  (+mom,+flow) +3.43%/mo, (+mom,−flow) +2.37%, (−mom,+flow) −1.15%,
  (−mom,−flow) −4.06%/mo — flow separates within each momentum state.
- V1 too thin (10 months); V2 too broad — vetoes months that still
  earned +0.78%/mo, giving back return for vol reduction only.

**Honest caveats:** in-sample on the same 2007→2026 window where the
regime6m gate itself was selected (registry already flags that bias);
mark-only sector-weight ledger, not the stock-basket expression;
monthly flow is coarse and vetoes cluster; ~61 vetoed months ≈ 28
effective episodes. This is a *candidate paper variant*, not a deploy.

## Investor-type divergence (card ask #3)

`set-investor-type-wayback*` coverage is **unusable for time-series**,
confirming the sibling audit: `set-investor-type-wayback-net.csv` = 28
rows across 28 dates 2022-05-05 → 2023-03-29 (23 `chart5d` + 5
`summary` snapshots, SET+MAI); `set-investor-type-wayback-summary.csv`
= 20 rows on just **5 dates**; 11 raw JSON snapshots. ~11 months of
scattered snapshots cannot test foreign-vs-institution-vs-retail
divergence. The live API serves only trailing ~5d daily + 13 monthly
points (`?period=1Y`); the forward collector
(`experiments/fdi-sector-impact/research/fetch_set_investor_type.py`)
accrues daily granularity going forward — revisit in ~18–24 months or
if a free historical source appears.

## Verdict & overlay spec

- **Index-level timing: NULL.** Flow coincides with (0.51–0.58) and
  mildly chases (≤0.42 at k<0) index returns; forward correlations are
  return-autocorrelation artifacts (incremental |t| ≤ 1.5). No
  threshold/decile rule survives at index level.
- **On top of regime6m for sector-mom12: candidate YES.** The
  flow-confirmation veto (V3: flat when knowable monthly
  `net_int ≤ 0`) improved the real ledger +0.39× total, Sharpe
  0.548→0.711, maxDD −44%→−25%, placebo p<0.003, both eras, incremental
  to price momentum. Spec for a **paper** variant (not live):
  `live/set_sector_paper.py --flow-veto netint` — at each month-end M
  rebalance, read `set-foreign-trade.csv` month M−1; if
  `(buy−sell)/(buy+sell) ≤ 0` force flat for earn month M+1; costs per
  existing convention (full-book transition = 1.0×0.15%). Data feed
  needs a monthly refresh of the setmktstat CSV (currently a manual
  lab file) or the daily collector once accrued. Recommend carding the
  paper-ledger variant under the same forward-OOS standard as
  sector-mom12 itself before any live consideration.
- MAI columns in `set-foreign-trade.csv` exist from 2001-09 but are a
  different venue (~0.1–1.4bn฿ vs SET ~20–1000bn฿ monthly) — excluded.
