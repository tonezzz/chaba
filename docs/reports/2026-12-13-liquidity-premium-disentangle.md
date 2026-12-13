# SET liquidity-premium disentangle — is mom6 edge just the neglect premium?

Card: `set-factor-liquidity-premium` (OPS-2222 program `set-trading-strategy`)
Date: 2026-12-13 · Dispatch: dispatch-wt-25691213-125522-on-tony-dell-exec-checkout-exp
Research-only — live OOS paper ledgers (`~/set-eval/paper/*`) untouched.

## Question

OPS-2277 showed the mom6 basket edge collapses under a liquidity floor
(SET50 +183%→+56%, SET100 +372%→+94%) and that momentum picks lean on
thin names. Is the factor **momentum at all**, or just an
**illiquidity/neglect premium**? Test turnover as a standalone sort
key plus momentum-within-liquidity-strata.

## Data

- `data/set50_stocks/` — 51 names (56 CSVs − 5 index rows); `data/set100_stocks/`
  — 100 names (105 − 5). Daily OHLCV, current constituents only
  (survivorship caveat carries over from OPS-2277).
- **Schema: all 163 CSVs are `date,open,high,low,close,volume`** —
  no turnover column. Daily turnover = `close × volume` (THB; volume
  is shares). Zero/NaN volumes: none. THCOM series ends 2026-09-25;
  MRDIYT only from 2025-11-05.
- Benches: `data/set50.csv`, `data/set100.csv` (both cover the window).

## Rules (identical to set_factor_paper.py / OPS-2277 run)

Monthly month-end rebalance at close; top-10 equal weight; weights
drift between rebalances; cost 0.15% × portfolio turnover; window
**2016-01-04 → 2026-12-11**. Engine is `research/liquidity_premium_test.py`
— `run()` is `live/set_factor_paper.py`'s loop verbatim, generalized to
arbitrary score panels. mom6 run reproduces the published numbers
exactly (SET50 +183.3%/0.58/−39.4%, SET100 +371.6%/0.74/−43.0%) —
engine verified.

**Factor:** `L` = trailing-252-trading-day **median** daily turnover
(`min_periods=126`), computed per stock on its own trading days then
ffilled to the bench calendar.

| run | score | pick rule |
|---|---|---|
| `mom6` | 126d return | top-10 (reference) |
| `liq_desc` | +L | top-10 most-traded |
| `liq_asc` | −L | bottom-10 least-traded (neglect) |
| `mom6_liq` | mom6 s.t. L > cross-median(L) | momentum in liquid half |
| `mom6_illiq` | mom6 s.t. L ≤ cross-median(L) | momentum in thin half (extra) |

Run (d) size proxy: **skipped** — no shares-outstanding data in the
CSVs; turnover is the proxy (spec-sanctioned).

**Convention caveat (inherited, affects all runs equally):**
`resample("ME").last()` yields *calendar* month-end labels; a rebalance
fires only when that date is itself a trading day → **87 of 132 months**
rebalanced (~1/3 of months skip, weights drift ~2 months). Same quirk
produced every published number; kept for comparability, flagged here.

## Results — 2016-01-04 → 2026-12-11, cost 0.15%×turnover

### SET50 universe (51 names)

| run | total ret | CAGR | Sharpe | maxDD | vs SET50 idx | vs SET100 idx | avg rebal TO | basket med L at pick |
|---|---|---|---|---|---|---|---|---|
| mom6 | +183.3% | +10.0% | 0.58 | −39.4% | +23.2% | +18.3% | 69.1% | 377M THB/d |
| liq_desc | **−3.3%** | −0.3% | 0.07 | −56.2% | +23.2% | +18.3% | 23.6% | 1226M |
| **liq_asc** | **+267.3%** | **+12.6%** | **0.77** | −38.5% | +23.2% | +18.3% | 24.0% | **122M** (p10 90M) |
| mom6_liq | +12.7% | +1.1% | 0.15 | −44.9% | +23.2% | +18.3% | 60.2% | 786M |
| mom6_illiq | +146.1% | +8.6% | 0.54 | −44.8% | +23.2% | +18.3% | 58.6% | 233M |

Index buy-hold (same window): SET50 +23.2%/CAGR 1.9%/Sharpe 0.20/maxDD
−43.6%; SET100 +18.3%/1.6%/0.18/−45.0%.

### SET100 universe (100 names)

| run | total ret | CAGR | Sharpe | maxDD | vs SET100 idx | vs SET50 idx | avg rebal TO | basket med L at pick |
|---|---|---|---|---|---|---|---|---|
| mom6 | +371.6% | +15.2% | 0.74 | −43.0% | +18.3% | +23.2% | 82.1% | 152M THB/d |
| liq_desc | **−5.8%** | −0.5% | 0.06 | −56.2% | +18.3% | +23.2% | 24.1% | 1226M |
| **liq_asc** | **+650.5%** | **+20.2%** | **1.11** | −63.7% | +18.3% | +23.2% | 23.3% | **19.8M** (p10 5.8M) |
| mom6_liq | +1.2% | +0.1% | 0.12 | −47.0% | +18.3% | +23.2% | 74.9% | 466M |
| mom6_illiq | +572.5% | +19.0% | 0.94 | −45.6% | +18.3% | +23.2% | 73.1% | 69M |

## Reading

1. **The neglect premium is real and large.** `liq_asc` — bottom-10 by
   trailing turnover, *no momentum at all* — beats `mom6` on both
   universes (+267% vs +183%; +650% vs +372%) and both indexes by an
   order of magnitude. It also has the best Sharpe of any run.

2. **mom6 adds nothing beyond turnover sorting.** Within the liquid
   half (`mom6_liq`) momentum is dead: +12.7%/+1.2% over ~11y,
   Sharpe 0.15/0.12 — statistically indistinguishable from flat and far
   below the index. Within the thin half (`mom6_illiq`) momentum
   *underperforms* plain neglect sorting (+146% vs +267%; +572% vs
   +650%). At every liquidity stratum, turnover sorting ≥ momentum.

3. **liq_desc falsifies the spec's ">~index" expectation.** Top-10
   *most-traded* names returned −3.3%/−5.8% — worse than both indexes
   and the worst Sharpe (0.06–0.07). High-turnover ≠ large-cap index
   membership; it selects the speculative high-beta names (PTT, KBANK,
   CPALL, ADVACT…) equal-weighted, which badly lagged cap-weighted
   SET over the window.

4. **The baskets are genuinely thin at selection.** `liq_asc` picks
   trade at ~122M THB/day median on SET50 but only **~20M/day (p10
   ~6M)** on SET100 — names like JTS, TFG, MOSHI, MRDIYT recur. A real
   portfolio cannot deploy meaningful size there; the 0.15% flat cost
   massively understates impact costs for this basket, so +650% is a
   gross-of-capacity ceiling, not a harvestable return.

5. **Persistence:** liq_asc ≥ mom6 in ~8/11 years on SET50 and most
   years on SET100 (2021 was a near-tie melt-up for both; 2025 mom6
   crashed −38% while liq_asc made +9%). Not a single-episode artifact.

6. **Pick overlap:** mom6∩liq_desc ≈ 0.6–1.8 names/month — momentum
   picks are *not* the liquid names. mom6_liq∩liq_desc ≈ 2–4 (forced
   overlap by the liquidity gate). Confirms OPS-2277: the mom6 edge
   lives in the thin tail.

## Verdict

**No — mom6 does not add anything beyond turnover sorting.** The
apparent momentum factor is the SET illiquidity/neglect premium: pure
turnover-ascending selection beats momentum outright on both
universes, momentum is dead inside the liquid half, and inside the
illiquid half turnover sorting still beats it. Any live interpretation
of the mom6 basket should be re-labelled a *neglect/illiquidity*
strategy — with the capacity caveat that its edge concentrates in
names too thin to trade at size.

## Caveats

- **Survivorship:** current constituents only; delisted losers absent
  from every run (bound from OPS-2277 still open).
- **Capacity/impact:** 0.15%×portfolio-turnover is the paper convention;
  for ~20M THB/day names real costs are multiples higher → liq_asc net
  returns are overstated, possibly severely.
- **Size vs liquidity conflation:** turnover proxies both size and
  attention; shares outstanding unavailable → cannot separate a pure
  size factor (run d skipped per spec).
- **Rebalance quirk:** 87/132 month-ends actually fire (calendar
  month-end must be a trading day) — inherited convention.
- Data gaps: THCOM ends 2026-09-25, MRDIYT from 2025-11-05.

## Reproduce

```bash
# on tony-dell exec checkout (data/ is gitignored, lives there only)
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
PY=.venv/bin/python   # or the exec checkout's .venv
$PY research/liquidity_premium_test.py --data data \
    --stocks set50_stocks --bench set50.csv --bench2 set100.csv \
    --from 2016-01-04 --to 2026-12-11 --out /tmp/liqout50
$PY research/liquidity_premium_test.py --data data \
    --stocks set100_stocks --bench set100.csv --bench2 set50.csv \
    --from 2016-01-04 --to 2026-12-11 --out /tmp/liqout100
```

Summary JSONs (incl. every monthly pick list):
`docs/reports/liquidity-premium-disentangle-2026-12-13/summary_{set50_stocks,set100_stocks}.json`
Daily ledgers stayed in `/tmp/liqfull{50,100}/` on tony-dell.
