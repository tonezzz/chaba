# SET foreign-flow rotation overlay — is the cross-sectional signal harvestable?

**Date:** 2026-12-18 · **Card:** lab-flow-rotation-overlay
**Follow-up to:** lab-set-foreign-flow-signal (OPS-0128,
`docs/reports/set-foreign-flow-2026-12-18.md`). Prior verdict: the
monthly foreign-flow signal is **cross-sectional** (which basket), not
temporal (when). This card tests whether that is harvestable as a
rotation overlay vs SET50 buy-and-hold, net of costs.

## TL;DR — VERDICT: ONE MARGINAL SURVIVOR, ERA-DECAYED → MONITOR-ONLY, NO LIVE BOOK

- **Pre-registered timing (signal month t → earn month t+1, "next
  month-start"): all 3 variants NULL.** Net Sharpes 0.36–0.37 vs SET50
  BH 0.42; shifted-flow placebo p = 0.19–0.69. Nothing beats the
  benchmark net of costs.
- **Publication-lag timing (signal t → earn t+2 — the honest read per
  OPS-0128's convention, since monthly setmktstat publishes weeks after
  month-end): V1 tilt survives.** Net Sharpe **0.454 vs 0.422**, net ann
  +7.4% vs +6.7%, maxDD equal (0.584 both — the strategy is ~93%
  SET50). Shifted-flow placebo p_sharpe <0.002 (0/500), random-month
  p = 0.010 — survives Bonferroni over the 3-variant family. V2 NULL
  both lags; V3 marginal (p 0.086 shift / 0.034 random, does not beat
  bench Sharpe, fails Bonferroni).
- **But the edge is era-concentrated and economically thin.** All net
  excess vs SET50 BH accrues in 2001–2010 (+24.5% cumulative); 2011–2018
  −2.5% and 2019–2026 −5.2%. The mechanism is structural: the
  {tourism,estates,operations} composite is simply a better asset
  (BH Sharpe 0.489 vs SET50 0.422 full-era; still 0.323 vs 0.208
  post-2010) — the flow signal times *when* to hold it, but only ~7%
  of months fire and there are just **19 episodes in 25 years**.
  Net edge over bench ≈ **+0.7%/yr** before considering that the
  recent decade shows negative excess.
- **Signal frequency is tradeable but thin:** fz12>+1.5 fires 21/300
  tradable months (7.0%), fz24<−1.5 fires 20/300 (6.7%) — above the
  card's 5% floor, but ~19 independent bets is the whole sample.
- **Done-when answer:** under the *implementable* timing the rotation
  overlay DOES beat SET50 BH net of costs with p<0.10 (V1@lag1,
  p<0.002) — but the literal pre-registered timing fails and the
  survivor decays post-2010. **Recommendation: do NOT card live-book
  integration.** Flow stays a `watch_state` regime *input* (the
  OPS-2625 framing), not a position driver. Revisit only when the
  daily investor-type collector (`research/fetch_set_investor_type.py`)
  has ~18–24 months of accrued rows — same trigger as OPS-0128.

## Setup

Script: `experiments/fdi-sector-impact/research/flow_rotation_overlay.py`
(signals reused **verbatim** from `research/flow_study.py`:
`net_int`, `fz12`/`fz24` z-scores, `build_monthly_panels`,
`shifted_flow`).

**Tradable universe:** 300 months, 2001-12 → 2026-11 (flow history
starts 1995 but SET50 index data starts 2001-09; 83 non-finite months
dropped — early flow era + scattered member gaps). Returns = monthly
sums of daily log returns per event_study convention (split-masked,
≥half members/day, ≥10 valid days/month).

**Assets:** CYC = EW mean of monthly log returns of
{tourism, estates, operations}; PETRO = petrochem_utilities
(IRPC IVL PTT PTTEP PTTGC TOP BCP); BENCH = SET50.

**Rules** (gross fully-invested, weights decided at signal month,
earned 1+lag months later):

| var | rule |
|---|---|
| V1 | fz12>+1.5 → 100% CYC, else 100% SET50 |
| V2 | fz24<−1.5 → 100% SET50, else 100% PETRO |
| V3 | 50% V1 + 50% V2 (gross capped at 100%) |

**Costs:** buy 30bps / sell 40bps per unit of weight change
(backtest.py stack; a full A→B switch = 70bps). Charged monthly on
rebalance months.

**Placebos (B=500 each, per variant×lag):**
- P1 shifted-flow (primary): circular shift of net_int by k∈[12,36],
  z-scores + full strategy rerun — preserves flow autocorrelation.
- P2 random-month: same signal-month count drawn uniformly in the
  tradable era (frequency-matched, clustering destroyed → honestly
  *higher* turnover/cost).

## Results (net of costs)

| var | lag | net Sharpe | net ann | maxDD | bench Sharpe | ΔSharpe | Δann | p_shift | p_rand | trades/mo |
|---|---|---|---|---|---|---|---|---|---|---|
| V1 | 0 | 0.368 | 5.6% | 0.584 | 0.422 | −0.054 | −1.1pp | 0.686 | 0.580 | 0.128 |
| V2 | 0 | 0.363 | 6.6% | 0.698 | 0.422 | −0.059 | −0.1pp | 0.188 | 0.172 | 0.122 |
| V3 | 0 | 0.370 | 6.1% | 0.613 | 0.422 | −0.053 | −0.6pp | 0.276 | 0.274 | 0.125 |
| **V1** | **1** | **0.454** | **7.4%** | **0.584** | **0.422** | **+0.032** | **+0.7pp** | **<0.002** | **0.010** | 0.128 |
| V2 | 1 | 0.352 | 6.3% | n/a | 0.422 | −0.070 | −0.4pp | 0.230 | 0.250 | 0.122 |
| V3 | 1 | 0.397 | 6.8% | n/a | 0.422 | −0.025 | +0.1pp | 0.086 | 0.034 | 0.125 |

(lag0 = enter month-start t+1 — lookahead-contaminated since monthly
flow publishes weeks into t+1; lag1 = enter t+2, the implementable
read. Placebo Sharpe means ≈0.33–0.38 across cells — the shifted-flow
null is itself a decent strategy because CYC/PETRO have structural
premia; the test is whether *timing* adds anything.)

Bonferroni α = 0.10/3 = 0.033: only **V1@lag1** survives
(p_shift <0.002, p_rand 0.010). V3@lag1 passes raw p<0.10 on the
random placebo (0.034) but fails Bonferroni and never beats bench
Sharpe.

## Attribution (V1@lag1)

- 19 CYC episodes in 25y (mostly 1-month holds; longest 3mo
  2005-01→03). CYC-held months: 21 of 300.
- Cumulative excess vs SET50 BH: **+30.3% earned during CYC months,
  −13.6% cost drag on the 279 SET50 months** (39 rebalances × ~70bps
  round-trip ≈ the drag) → net +16.7% total excess.
- **Era split (net excess vs bench):** 2001–2010 **+24.5%**;
  2011–2018 **−2.5%**; 2019–2026 **−5.2%**. The edge is a 2000s
  phenomenon; recent decade is net negative even though the full-era
  Sharpe still clears the benchmark.
- Structural context: CYC BH Sharpe 0.489 vs SET50 0.422 (full era);
  post-2010 CYC 0.323 vs SET50 0.208 — the basket premium persists but
  thins; PETRO collapses post-2010 (BH ann −2.1%), which is why V2 is
  dead regardless of signal.

## Interpretation

The OPS-0128 read holds and sharpens: foreign-flow z-scores carry
**cross-sectional regime information** — extreme-buy months precede
cyclical-basket outperformance — but at monthly frequency it is (a)
too rare to compound (7% duty cycle, 19 episodes), (b) too delayed to
matter at lag0, and (c) apparently decaying as SET composition and the
2025-11 investor-type bucket break erode the 1995–2026 sample's
relevance. The one survivor earns its keep mostly in-sample-of-the-
2000s. This is a **monitoring signal, not a book**: consistent with
OPS-2625's "REGIME/timing input, not a standalone book" framing.

## Done-when

- ≥3 variants scored vs both placebos: **yes** — V1/V2/V3 × lag0/lag1,
  500 shifted-flow + 500 random-month draws each (12,000 strategy
  runs).
- Beats SET50 BH net of costs with p<0.10: **only V1@lag1**
  (p_shift<0.002, p_rand=0.010, survives Bonferroni); literal lag0 all
  NULL.
- Live-book integration card: **NOT proposed** — survivor is
  era-concentrated (+24.5% of +16.7% net excess in 2001–2010),
  +0.7%/yr net edge, 19 episodes. Lane closes as **weak-positive /
  monitor-only**, not a clean NULL: the signal is real cross-sectionally
  but not harvestable at monthly granularity in this era.
- Revisit trigger (unchanged from OPS-0128): ~18–24 months of accrued
  daily investor-type flow via `research/fetch_set_investor_type.py`,
  or a paid SET historical daily product.

## Reproduce

```bash
cd experiments/fdi-sector-impact
# data (gitignored): set_stocks/*.csv + set-foreign-trade.csv
#   (see set-foreign-flow-2026-12-18.md §Reproduce for provenance)
../../.venv/bin/python research/flow_rotation_overlay.py --boot 500 --seed 7
# outputs: data/flow_rotation_{monthly,placebo,verdict}.{csv}
#          data/flow_rotation_overlay.json
```
