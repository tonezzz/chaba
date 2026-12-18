# SET foreign-flow signal — does foreign net buy/sell predict basket returns?

**Date:** 2026-12-18 · **Card:** lab-set-foreign-flow-signal
**Lane:** flow-based successor to the event/news lane (4 NULLs —
`scripts`-scheduled macro is crowded; positioning data is the
proposed differentiator).

## TL;DR — VERDICT: SIGNAL EXISTS CROSS-SECTIONALLY, NO STANDALONE RULE SURVIVES COSTS

- **Data audit (the card's first gate): daily investor-type flow is
  NOT publicly available historically.** set.or.th's API serves only
  the trailing ~5 trading days daily (`investor-type-chart`, no
  date-range params — all ignored) plus 13 monthly points
  (`?period=1Y`). Every other period value 400s; NVDR endpoints are
  latest-day only; the site 403s non-browser agents (playwright+chrome
  required); Wayback holds ~6 scattered 5D snapshots (2022–23). Daily
  granularity can only accrue **forward** — a collector is committed
  (`research/fetch_set_investor_type.py`). **Monthly fallback used:**
  383 gap-free months, 1995-01 → 2026-11. Power cost vs daily: ~12x
  fewer independent observations and no 5d/20d z-score resolution —
  monthly analogs (12m/24m z, 3m momentum) used instead.
- **H1a (foreign net-buy z>+1.5 → positive forward excess): NULL at
  index level, POSITIVE cross-sectionally.** SET/SET50/SET100/SETHD/
  banks/healthcare/logistics/suppliers/telecom all NULL. But
  domestic-demand cyclicals — **tourism, estates, operations** —
  show +3.6% to +7.2% mean 3-month excess vs SET after fz12>+1.5
  episodes (n_ep 19–24, shifted-flow placebo p≤0.002, Bonferroni
  survivors). LOO-mean stays positive (not single-episode driven).
- **H1b (extreme foreign selling → negative drift): PARTIAL, same
  cross-sectional shape.** **petrochem_utilities** −4.7%/−4.1% mean
  3m excess after fz24/fz12<−1.5 episodes (p≤0.002 both z-windows,
  both lags — the most consistent cell in the family); construction
  −1.75%/1m and utilities same direction weaker. Again: cyclicals
  vs SET, not index drift.
- **H1c (flow as regime filter): NOT SUPPORTED.** Within SET
  6m-momentum regimes, flow-sell episodes in uptrends produced
  *positive* excess (+0.9%) — momentum dominates; no gating benefit
  demonstrated.
- **Costs verdict: NO standalone flow rule survives.** LONG/FLAT
  fz24>+1.0 monthly strategies: net Sharpes −0.16…+0.36 vs SET50
  BH +0.43; best cell (electronics +0.36) sits inside its own
  shifted-placebo distribution (p90 +0.32) and below benchmark.
  The signal is **coincident/regime information** (which basket, not
  when to be long the market) — usable as a sector-rotation input,
  not a timer. That matches the sibling card's framing
  (OPS-2625: "REGIME/timing input, not a standalone book").

## Data audit detail (verified 2026-12-18, ~45 min timebox)

| Source | Granularity | History | Access |
|---|---|---|---|
| `set-foreign-trade.csv` (gold-lab, setmktstat) | monthly buy+sell, M฿ | 1995-01→2026-11, 383 obs gap-free | file (copied to `experiments/fdi-sector-impact/data/`) |
| `GET /api/set/market/{SET,MAI}/investor-type-chart` (no period / `?period=5D`) | **daily** net buy/sell per type, THB | **trailing ~5 trading days only** — date params ignored | 403 to curl; needs playwright+chrome |
| same, `?period=1Y` | monthly net per type | 13 months | same |
| `?period=` other (3M/6M/1W/1M/2W/1Q/2Y/MAX/…) | — | all 400 | — |
| `/api/set/nvdr-trade/{overview,comparative-data}` | daily NVDR trade stats | latest day only | same |
| Wayback CDX | `investor-type-chart?period=5D` snapshots | ~6 captures 2022-05→2023-10 | useless for series |

Composition caveat: SET changed investor-type buckets **2025-11-16**
(TRS moved foreign→proprietary); the site's own remark flags
non-comparability around the break — affects only the last ~13
months of the sample.

## Method

Script: `experiments/fdi-sector-impact/research/flow_study.py`
(pre-registered in `docs/ssot/idea-register.yml` id=`set-foreign-flow`
before scoring).

**Flow features** per calendar month t: `net_int = (buy−sell)/(buy+sell)`
(scale-free intensity), `fz12`/`fz24` = z-score vs trailing 12/24
months, `mom3` = 3-month sum. Threshold |z|>1.5.

**Returns:** daily siamchart closes → member-level log returns →
EW basket panels (event_study convention, ≥half members/day) →
monthly sums (≥10 valid days). Excess = basket − SET monthly log
return. **Split fix:** siamchart closes are unadjusted — 40
member-days with |logret|>0.4 in ~30y are split/consolidation
artifacts (DELTA −2.33 on 2023-04-28, RAM −3.03 2019, …); masked to
NaN per member-day before averaging. Without this, one fake −77%
basket-month manufactured 13 of the 20 initial "survivors".

**Episodes, not months:** contiguous signal runs count once — only
the FIRST signal month's forward window is scored (kills the
serial-correlation n-inflation flagged in KNOWN_PITFALLS).
Window: enter close of last trading day of signal month t → months
(t+1..t+h], h∈{1,3}; **lag=1 variant (t+2..t+1+h) is primary** —
monthly setmktstat publishes weeks after month-end, so lag0 is the
optimistic bound.

**Placebo (card-mandated):** P1 shifted-flow — circular shift of
net_int by k∈[12,36] months, features recomputed, B=500 — preserves
flow autocorrelation + marginal distribution, destroys alignment.
P2 random-month reference (200 draws/cell). p_beat =
P(placebo episode-mean ≥ real) one-sided; family = 272 cells
(17 baskets × {fz24,fz12} × {buy,sell} × h{1,3} × lag{0,1}),
Bonferroni α=0.00018. SET excluded from scoring (excess≡0).

**Costs:** LONG/FLAT monthly strategy fz24>+1.0, buy 30bps / sell
40bps per flip (~0.70% RT), benchmark SET50 BH; strategy placebo =
same procedure on 200 shifted-flow replicates.

## Results

Family cells with p_beat<0.002 (Bonferroni survivors, n=7 of 272):

| basket | z | dir | h | lag | ep_n | mean excess | reading |
|---|---|---|---|---|---|---|---|
| tourism | fz12 | buy | 3m | 1 | 24 | **+7.2%** | robust (LOO +5.2..+8.3) |
| operations | fz12 | buy | 3m | 1 | 19 | **+3.6%** | robust (LOO +2.8..+4.6) |
| estates | fz12 | buy | 3m | 1 | 20 | **+4.6%** | robust (LOO +2.5..+5.6) |
| petrochem_utilities | fz24 | sell | 3m | 1 | 18 | **−4.7%** | consistent fz12 too (−4.1%) |
| petrochem_utilities | fz12 | sell | 3m | 1 | 19 | **−4.1%** | — |
| construction | fz12 | sell | 1m | 1 | 22 | −1.8% | modest |
| telecom | fz24 | sell | 1m | 0 | 18 | −2.7% | lag0-only → fragile |

Consistency read: buy-side lives **only** at h=3/lag=1 (h1 ≈ 0, lag0
same sign but p 0.16–0.33) — i.e. the honest publication-lag window;
sell-side petrochem is the family-consistent cell (both z-windows,
both lags negative, p≤0.05). Effect is **2–4 months out, cross-
sectional** (cyclicals vs cap-weighted SET), not index timing.

Strategy legs (net of costs, vs SET50 BH Sharpe +0.43):

| basket | net Sharpe | gross | flips | flat% | plac p90 |
|---|---|---|---|---|---|
| electronics* | +0.36 | +0.41 | 80 | ~50 | +0.32 |
| SET | −0.06 | +0.02 | 80 | ~50 | +0.11 |
| SET50 | −0.16 | +0.005 | 80 | ~50 | +0.30 |
| banks | −0.05 | +0.01 | 80 | ~50 | +0.16 |
| power | −0.10 | +0.03 | 80 | ~50 | +0.12 |
| petrochem_utilities | −0.00 | +0.08 | 80 | ~50 | +0.31 |

*electronics ≡ fitout (identical 4-ticker basket — counted once here);
utilities/petrochem share PTT/PTTEP/PTTGC/TOP/BCP — effective
independent baskets ≈ 15, not 17.

Regime interaction (H1c): flow-sell episodes during SET 6m-positive
regimes → **+0.9%** mean excess (n=283 basket-episodes); during
6m-negative → +0.2%. Foreign selling into uptrends does NOT precede
drops — momentum dominates; flow adds no gate.

## Interpretation

Foreign net-buy intensity is a **risk-appetite coincident indicator**:
extreme-buy months are followed by domestic-cyclical outperformance
(tourism/estates/operations — the baskets foreigners actually reach
for in risk-on), extreme-sell months by petrochem/construction
underperformance. It does NOT time the index and does NOT survive as
a standalone book after costs — consistent with the 4 event-lane
NULLs: the exploitable content is cross-sectional/regime, not
directional timing.

## What daily granularity would buy (if pursued)

5d/20d flow z-scores vs daily returns → ~12x observations, episode
counts ~5–10x, ability to test 1–4 week lead-lag (the actual
"smart money leads" horizon). Requires forward accrual via
`research/fetch_set_investor_type.py` (playwright+chrome host —
tony-dell pattern) or a paid SET data product. Revisit trigger:
~18–24 months of accrued daily rows, or if a free historical daily
source appears.

## Reproduce

```bash
cd experiments/fdi-sector-impact
# data (gitignored): fetch_set_archive.py --force (siamchart zips) +
#   copy gold-lab set-foreign-trade.csv -> data/
.venv/bin/python research/flow_study.py --boot 500 --seed 7
# outputs: data/flow_{features,signals,placebo,placebo_random,regime}.{csv}
#          data/flow_study.json
```
