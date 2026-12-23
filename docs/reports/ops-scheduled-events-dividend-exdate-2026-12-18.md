# Scheduled-events anomaly 4 — dividend ex-date behavior on SET

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha (OPS-2609)
**Script:** `experiments/fdi-sector-impact/research/dividend_exdate_study.py`
**Data:** `experiments/fdi-sector-impact/data/dividend_exdate_study.json`
+ `dividend_exdate_events.csv` (gitignored, 5,476 scored events).
Events: `trading-strategy-eval/corporate-actions-v1.jsonl`
kind=cash_dividend (SET API XD + Yahoo deep-history merge);
prices `set_pit_stocks` raw close; bench = SET index.

**Honest caveat (per card spec):** ex-dates are the MOST
pre-announced events in the market — the dividend calendar is
published weeks ahead. Any edge is second-order: who is forced to
trade (fund flows, retail capture demand, tax clientele), not the
drop itself.

## Universe & method

- 5,590 cash-dividend events / 238 tickers → **5,476 scored**
  (12 no-price, 80 est-window fail, 22 edge); span 1990→2026-11.
- Market-model CAR vs SET (est [−60,−11], min 30 obs) on windows
  that EXCLUDE the ex-day where the hypothesis requires it:
  `m10_1`/`m5_1` = pre-ex run-up days −10..−1 / −5..−1; `d0` =
  ex-day; `p1x..p20x` = post-ex days +1..+20.
- `div_yield = dividend_thb / close[t0−1]`; `resid_d0 = car_d0 +
  div_yield` (≈0 ⇒ drop is exactly mechanical).
- Placebo: same ticker, CAR at t0 shifted ±126 trading days.
- Cluster-t by xdate (Thai dividends cluster May–Sep — many events
  share a date).

## Results

| window | real mean | t | cluster t | placebo mean | plac−real t |
|---|---|---|---|---|---|
| m10_1 (pre-ex −10..−1) | **+0.86%** | +7.1 | +6.8 | −0.11% | **−6.9** |
| m5_1 (pre-ex −5..−1) | +0.26% | +2.8 | +2.7 | −0.11% | −3.5 |
| d0 (ex-day) | −2.85% | −46.8 | −41.7 | −0.05% | +43.5 |
| div_yield | +3.03% | — | — | — | — |
| resid_d0 | +0.18% | +0.9 | +0.9 | — | n.s. |
| p1x | −0.23% | −8.3 | −7.7 | −0.02% | +6.0 |
| p5x | −0.53% | −7.9 | −7.0 | −0.07% | +5.3 |
| p10x | −0.92% | −7.1 | −6.6 | −0.20% | +4.7 |
| p20x | −0.89% | −5.3 | −5.0 | −0.61% | +1.4 |

**The pattern is a clean capture round-trip:**

1. **Pre-ex run-up is real and yield-scaled.** +0.86%/10td
   placebo-clean; high-yield tercile (mean yield 6.4%) m5_1 =
   **+0.58% (t=+4.6)** vs mid −0.06% / low +0.27% — capture demand
   concentrates where the dividend is biggest.
2. **The ex-drop is mechanical.** car_d0 −2.85% ≈ −div_yield 3.03%;
   residual +0.18% n.s. — the market prices the dividend correctly
   on the day. (SET50 subset slightly OVER-drops: resid −0.31%,
   t=−2.8 — liquid names shed a bit extra ex-date.)
3. **Post-ex fade is real.** −0.53%/5td, −0.92%/10td, placebo-clean
   through day 10, then stalls (p20x diff n.s.) — the capture bid
   unwinds.
4. **Under/over-drop split is informative:** names that fell LESS
   than the dividend (capture-propped) go on to +0.22%/20td n.s.;
   names that fell MORE keep bleeding **−2.01%/20td (t=−7.7)** —
   the over-dropped cohort is a continuation/avoid signal.
5. **Decay check — the anomaly is GROWING, not decaying:**
   pre-ex m5_1 ≈ 0 pre-2017 (t=−0.24) → **+0.56% post-2017
   (t=+6.5)**. Retail dividend-capture participation on SET has
   increased. Post-ex fade exists in both eras (−1.36% early,
   −0.43% late p20x) but is weaker recently.

## Verdict

**REAL anomaly — but the tradeable margin is thin.**

- Best harvestable window: buy cum-dividend ~10td pre-ex, sell
  before ex-date → +0.86% gross vs ~0.70% round-trip costs ≈
  **+0.16%/event net** — marginal, and forfeits the dividend
  itself. Holding through ex captures the dividend but eats the
  fade.
- The durable value is **second-order**: (a) dividend-capture
  entries for income books should time the *post-fade* window
  (buy after day ~+5 post-ex when the capture premium has
  unwound); (b) over-dropped names are a −2%/20td continuation
  signal (avoid / short-watch); (c) yield-scaled run-up says the
  flow is predictable enough to position for, but the edge is
  competed toward zero by exactly the retail flow creating it.
- Not a standalone strategy; a legitimate input to
  dividend-timing and LS candidate screens.
