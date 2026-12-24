# Dispatch outcome — set-factor-liquidity-premium

**Verdict: mom6 adds nothing beyond turnover sorting — the SET basket
edge is the neglect/illiquidity premium.**

## What was done

- Verified data: all 163 stock/index CSVs under
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`
  share schema `date,open,high,low,close,volume` — no turnover column,
  so turnover = `close × volume` (THB). No zero/NaN volumes.
- Wrote `experiments/gold-thb-usd-causality/research/liquidity_premium_test.py`
  — `run()` is `live/set_factor_paper.py`'s engine verbatim, generalized
  to arbitrary score panels. mom6 baseline reproduces the OPS-2277
  numbers exactly (+183.3% SET50 / +371.6% SET100), verifying the port.
- Ran 5 sort keys × 2 universes, window 2016-01-04→2026-12-11,
  month-end rebalance, top-10 EW, 0.15%×portfolio-turnover cost:
  `mom6`, `liq_desc`, `liq_asc`, `mom6_liq` (mom6 within above-median
  turnover), `mom6_illiq` (extra diagnostic).

## Results (total return / Sharpe)

| run | SET50 (51) | SET100 (100) |
|---|---|---|
| mom6 | +183.3% / 0.58 | +371.6% / 0.74 |
| liq_desc | −3.3% / 0.07 | −5.8% / 0.06 |
| **liq_asc** | **+267.3% / 0.77** | **+650.5% / 1.11** |
| mom6_liq | +12.7% / 0.15 | +1.2% / 0.12 |
| mom6_illiq | +146.1% / 0.54 | +572.5% / 0.94 |

Indexes (same window): SET50 +23.2%, SET100 +18.3%.

liq_asc picks trade ~122M THB/day median (SET50) / ~20M (SET100,
p10 ~6M) — capacity-bound; the 0.15% flat cost understates real impact
costs for that basket.

## Deliverables

- `docs/reports/2026-12-13-liquidity-premium-disentangle.md` — full
  report with tables, yearly stability, caveats, reproduce steps.
- `docs/reports/liquidity-premium-disentangle-2026-12-13/summary_{set50_stocks,set100_stocks}.json`
  — metrics + every monthly pick list.
- `experiments/gold-thb-usd-causality/research/liquidity_premium_test.py`
- Comms posted on `set-factor-liquidity-premium` and
  `set-trading-strategy` (OPS-2222).
- Commit `be139bc255d` on `dispatch/25691213-125522-on-tony-dell-exec-checkout-exp`
  (not pushed, per dispatch rules). Live ledgers/jobs untouched.

## Verify

```bash
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
.venv/bin/python research/liquidity_premium_test.py --data data \
  --stocks set50_stocks --bench set50.csv --bench2 set100.csv \
  --from 2016-01-04 --to 2026-12-11 --out /tmp/liqout50
```

lessons:
- `resample("ME").last().index` yields *calendar* month-end labels, not last trading days — `d in rebal` only fires when month-end is itself a trading day (87/132 months). Inherited verbatim from set_factor_paper.py/factor_test.py; reproduces published numbers but silently skips ~1/3 of monthly rebalances. Worth a card if the convention should be fixed.
- Dispatch worktrees lack the gitignored experiment `data/` — point `--data` at the exec checkout `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data` (read-only) and run with that checkout's `.venv/bin/python`.
- `docs/reports/` IS tracked in chaba (unlike root `reports/`); prior-run JSON artifacts live under `docs/reports/<slug>-<date>/`.
