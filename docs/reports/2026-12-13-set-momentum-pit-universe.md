# SET momentum basket — TRUE point-in-time universe (survivorship unmasked)

Card: `set-pit-constituents` follow-on (OPS-2289 done 2026-12-13; parent
OPS-2222 set-trading-strategy). Date: 2026-12-13.
Research-only — live OOS paper ledgers untouched.

## Question

OPS-2277 bounded survivorship by widening SET50→SET100 *current*
constituents and concluded the +183% was "not survivorship inflation".
Both universes were still today's snapshots. Now that OPS-2289
delivered `set_constituents_pit.csv` (8,097 membership intervals,
2005→2026, official SET review docs) and `set_pit_stocks/` prices
(siamchart archive keeps delisted names for the days they traded),
re-run the identical basket on the membership **as of each rebalance
date**.

## Method

`live/set_pit_factor_paper.py` — identical rules to
`set_factor_paper.py` (mom6 = pct_change(126), month-end rebalance,
top-10 equal weight, drift, 0.15%×turnover, window 2016-01-04→
2026-12-11) with two PIT gates at each rebalance:

- **membership**: `members_on(index, date)` from the PIT table
- **liveness**: raw price series must have a row within 45 days
  (delisted/suspended names can't be bought)

Delisting convention: a held name whose series ends freezes at last
close (ffill, 0%/day) until the next rebalance drops it — exit at
last price, **no terminal-loss haircut** (generous vs real SET
delisting outcomes; bounded to actual delistings now).

Data coverage: 295 price series harvested for all 323 PIT symbols;
the 33 with no archive rows all left index membership **before
2016** — zero impact on the window. Verified: 74 distinct names held,
24 of them NOT current SET50 (GLOW, TMB, ROBINS, JAS, DTAC, INTUCH…).

## Results — mom6 top10 monthly, 2016→2026-12-11

| universe | total ret | CAGR | Sharpe | maxDD | bench |
|---|---|---|---|---|---|
| SET50 **current** constituents (OPS-2277) | +183.3% | +10.0% | 0.58 | −39.4% | +23.2% |
| SET100 **current** constituents (OPS-2277) | +371.6% | +15.2% | 0.74 | −43.0% | +18.3% |
| **SET50 PIT** (this run) | **+28.9%** | +2.4% | **0.22** | −43.3% | +23.2% |
| **SET100 PIT** (this run) | **+38.2%** | +3.0% | **0.25** | −55.0% | +18.3% |
| SET50 PIT + turnover≥50M/day | **+10.1%** | +0.9% | **0.15** | −43.3% | +23.2% |

Summary JSONs: `docs/reports/set-momentum-pit-universe-2026-12-13/`
(ledgers in `~/pit-run/` on tony-dell).

## Reading

1. **The momentum edge was largely a data artifact.** True PIT
   cuts the SET50 basket from +183%/0.58 to **+28.9%/0.22** — a ~6×
   return inflation and sharpe cut by ~2.6×. SET100 PIT tells the
   same story (+372%→+38%). The earlier "widening helps" conclusion
   measured selection breadth on survivorship-biased snapshots; it
   does not survive contact with real membership history.

2. **Mechanism**: momentum's winners are disproportionately names
   that were members at the time but later left the index or
   delisted — the current-constituent backtest silently swaps them
   for today's survivors (and can even trade non-members pre-IPO).
   24 of 74 held names are not current SET50.

3. **Residual edge is thin**: +28.9% vs SET50 bench +23.2% over 11y
   (~0.5%/yr excess), sharpe 0.22, and the liquidity-gated variant is
   essentially flat (+10%). Not a strategy; possibly a factor worth
   keeping as a *screen input*, not a standalone basket.

4. **Index-level strategies unaffected** — `set_backtest.py` /
   `set_paper_trade.py` trade index CSVs, always PIT-clean. The
   `oos` vs `oos-mtf-g0` A/B remains the live evidence path.

## Caveats

- Exit-at-last-price is generous for genuine delistings (fraud/
  collapse cases go to ~0 in reality). The 24 non-current names
  include real delistings, so true result is likely *worse* than
  +28.9%, not better.
- 33 pre-2016 delisted symbols have no price data at all — irrelevant
  to this window, matters for any pre-2016 extension.
- `live_days=45` liveness gate is a convention, not a market rule.

## Addendum — PIT factor bake-off + delist-haircut sensitivity

Same day, same harness (`--score` extended with `momvol`=mom12/vol60
and `lowvol`=−vol60, defs from `factor_test.py`; `--delist-haircut PCT`
applies a one-time terminal loss on the first day after a held name's
series ends). 14 runs, same window.

| factor | SET50 PIT | SET100 PIT |
|---|---|---|
| mom6 | **+28.9% / 0.22** | **+38.2% / 0.25** |
| mom12 | −28.5% / −0.06 | −11.5% / 0.07 |
| mom12−1 | −16.4% / 0.01 | +28.2% / 0.22 |
| mom12/vol60 | −16.2% / 0.01 | −20.3% / 0.01 |
| low-vol60 | −19.1% / −0.07 | −31.3% / −0.20 |

Delist haircut on mom6: h=30/50/100 → **identical +28.9%**. Verified
cause, not a bug: across all 2,659 ledger days **zero** events of a
held name trading past its series end — SET removes names from index
membership at/before delisting, so the rebalance always exits them
while prices are still live. The freeze convention was never even
exercised; the haircut question is moot for this strategy shape.

**Verdict: no stock-level factor survives PIT.** mom6/mom12−1 are the
only non-negative factors and they're weak (sharpe ≤0.25, ~0.5%/yr
excess vs bench) and unstable across universes (mom12−1 flips sign
SET50→SET100). low-vol and risk-adjusted momentum are outright
negative — the low-vol factor even loads on soon-to-delist names
(frozen ffill → measured vol → 0), the exact trap PIT was built to
expose. Stock-level selection on daily bars has no edge here;
index-level trend strategies remain the only validated path.

Summary JSONs: `summary_bake-*_*.json` in this directory; ledgers in
`~/pit-run/` on tony-dell.
