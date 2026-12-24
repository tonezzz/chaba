# Dispatch outcome — vi-score v2 (cyclical penalty + moat pillar)

Card: `vi-score-v2-cyclical-penalty-moat-pillar-b1266f` (DEV-2296).
Commit: `257b0980468` on `dispatch/20261213-141202-deferred-improvement-do-not-di` (not pushed).

## What happened

The card is marked DEFERRED (do not dispatch until OPS-2286 paper track
has >=2 quarterly refreshes; ledger showed only 1). The dispatcher ran it
anyway, so I implemented v2 strictly as a **parallel opt-in variant** —
`--scorer v1` remains the default and every v1 code path is unchanged,
so the live paper track cannot be contaminated. Adoption is explicitly
gated on the card's own deferral rule + Tony's sign-off.

## Changes

- `scripts/vi-score.py`: `--scorer {v1,v2}`; v2 adds `ni_swing`
  (max/min positive-NI years) consistency penalty (>3x swing capped at
  0.5, scaled by min(1,3/swing)), a real moat formula (two timeseries
  margin CVs + continuous rd_rev + capex_rev; intangibles/nppe
  collected but NOT scored because they anti-predict 12m returns), and
  mid-cycle valuation (`ni_norm = min(3y-avg NI, positive-year median)`
  for swing>2 names) for earnings_yield and iv_earn.
- `scripts/vi-backtest.py`: `--scorer {v2}` sensitivity — adds ni_swing
  to consistency ranks and mid-cycle earnings_yield; full rerun
  produced `docs/reports/vi-backtest-v2-2026-12-13.{json,md}`.
- `docs/reports/vi-score-v2-proposal-2026-12-13.md`: full proposal.
- `docs/ssot/jobs/trading/2026-12-13-vi-score-v2-cyclical-moat.yml`:
  decision/job trail.

## Key finding (root cause of flat moat)

v1 moat = 0.33 for EVERY name because `revenue` was never populated:
`annualTotalRevenue`/`annualOperatingRevenue` were absent from
TS_TYPES and `incomeStatementHistory` is gutted upstream — so
capex_rev/rd_rev/has_rd/margin-CVs all sat at neutral defaults.
v2 fixes the data path (timeseries `annualOperatingRevenue` +
`_ratio_cv` margin CVs), not just the formula. Verified live: 16/16
smoke names scored moat=0.33 under v1.

## Validation

Backtest sensitivity (168/169 names, 2951 obs): TH edge preserved —
12m rho/date +0.183→+0.188, pooled +0.166→+0.171, Q5−Q1 +8.6pp, hit
57%; 6m spread +4.9→+6.2pp; 13/14 TH 12m dates positive (same lone
negative as v1). RCL.BK correctly detected at 16.4x swing. US unchanged
(still no edge, still excluded). ~22% of obs got mid-cycle earnings.

## Verify

```
python3 scripts/vi-score.py --scorer v2 --thai 8 --us 8 --no-bars
python3 scripts/vi-backtest.py --scorer v2 --out-prefix vi-backtest-v2   # uses data/vi-backtest cache
```

## lessons:

- vi-score.py v1 moat was flat because revenue was never fetched (no
  revenue type in TS_TYPES) + incomeStatementHistory is gutted — check
  data-path coverage before assuming a scoring formula is at fault.
- quoteSummary `incomeStatementHistory` is gutted; use
  fundamentals-timeseries `annualOperatingRevenue`/`annualOperatingIncome`
  for PIT-safe ratios (verified type in vi-backtest.py TS_TYPES).
- Deferred-gate cards can still be dispatched: safest pattern is an
  opt-in `--scorer v2` flag so the live track stays byte-identical.
- Board-api /comment returned "write lock saturated" once — retry after
  ~30s; it succeeded on the second attempt.
