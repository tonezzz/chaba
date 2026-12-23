# Scheduled-events anomaly 2 — calendar-effects scan on SET50

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha (OPS-2609)
**Script:** `experiments/fdi-sector-impact/research/calendar_effects_scan.py`
**Data:** `experiments/fdi-sector-impact/data/calendar_effects_scan.json`
+ `_detail.csv` (gitignored). Prices `set_pit_stocks` (raw close);
membership `set_constituents_pit.csv` (PIT SET50, 2005→2026).

**Honest caveat (per card spec):** scheduled events are the MOST
arbitraged class — any edge lives in second-order effects, not the
headline calendar itself.

## Universe & method

- 5,156 trading days, 2005-10-12 → 2026-12-17 (SET50 index starts
  2001; PIT membership coverage begins 2005).
- Two return series: **idx** = SET50 index log returns;
  **ew** = equal-weight mean of that day's valid SET50 members
  (144 unique symbols ever in SET50, 127 with prices; ≥10 members
  required per day).
- Calendar tags built on the SET trading calendar itself:
  - **TOM** window = last trading day of month → +3rd trading day of
    next month (anchor = first td of month, window [−1,+2]td).
  - **pre-holiday** = session before a ≥4-calendar-day trading gap
    (198 days, ~9/yr); post-holiday = first session back.
  - **December** = daily bucket + event window [0,+20]td from first
    December td; loser/winner split sorts members by November return.
  - **quarter-end** = [−2,+2]td around last td of quarter.
- Inference: iid t + cluster-t (month/quarter/year), one-sided
  `p_beat` vs 4,000 resampled same-geometry placebo windows,
  early/late-half decay split.

## Results

| effect | series | n | mean | t | placebo mean | p_beat | verdict |
|---|---|---|---|---|---|---|---|
| turn-of-month [−1,+2] | idx | 254 | +0.43% | +2.66 | +0.07% | 0.436 | NULL |
| turn-of-month [−1,+2] | ew−idx | 254 | −0.13% | −2.65 | −0.07% | 0.565 | NULL (sign flips vs idx) |
| pre-holiday d0 | idx | 198 | +0.04% | +0.50 | — | — | NULL |
| pre-holiday [0,+1] | idx | 198 | +0.17% | +1.09 | −0.01% | 0.467 | NULL |
| post-holiday d0 | idx | 198 | +0.14% | +1.13 | — | — | NULL |
| December daily | idx | 413d | +0.05%/d | +0.70 | — | — | NULL (Dec NOT weak on SET) |
| December [0,+20] | idx | 21 | +1.40% | +0.83 | +0.28% | 0.420 | NULL (underpowered) |
| quarter-end [−2,+2] | idx | 84 | +0.48% | +1.40 | ~0.00% | 0.429 | NULL |
| quarter-end [−2,+2] | ew−idx | 84 | +0.22% | +0.65 | −0.12% | 0.476 | NULL |

**The one survivor — December tax-loss cross-section:**

Each year, SET50 members are split by November return (median);
`spread = mean(Dec ret of losers) − mean(Dec ret of winners)`:

- December spread: **−1.59%/yr, t=−3.43, n=21y**
- Same construction in all other months (Feb–Nov): **−0.49%/mo,
  t=−2.23, n=210** — prior-month losers keep underperforming
  everywhere (plain short-term continuation), but December is
  ~3× stronger: **Dec−other = −1.10%, Welch t=−2.14**
- Sign consistency: negative in **15/21 years**; worst 2013 −5.7%,
  2015 −6.4%, 2018 −4.9%, 2024 −2.9%, 2025 −2.7%.
- **January rebound leg FAILS**: loser−winner Jan spread +0.32%,
  t=+0.44 (n=20) — no buy-the-washout confirmation.

## Verdict

**Headline calendar effects are arbitraged flat on SET** — no
turn-of-month, pre-holiday, quarter-end, or December index-level
effect survives the placebo screen (the raw TOM +0.43%/window
idx t=2.7 is market drift, p_beat=0.44, and *reverses sign* in the
EW member basket — mega-cap artifact at best).

**Survivor:** the December tax-loss loser−underperformance is a
genuine seasonal *cross-sectional* effect (t=−2.1 vs other months,
15/21y consistent) — but it is a **positioning/tilt input**
(underweight November losers into December), not a standalone
trade: harvesting the spread needs a short leg (SET short-sale
constraints) and the January rebound that would complete the
round-trip did not materialize.

Decay check: effect is present across the full sample; no early/late
asymmetry beyond the yearly sign pattern above. Costs: n/a for a
tilt; a hypothetical L/S harvest of ~1.1%/month gross vs 0.7% RT on
the short side only is marginal and borrow-constrained.
