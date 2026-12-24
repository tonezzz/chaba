# Dispatch outcome — set-momentum-survivorship-bound (OPS-2277)

## What changed

- `experiments/gold-thb-usd-causality/live/fetch_set100_stocks.py` (new):
  sibling of `fetch_set50_stocks.py`; 100 SET100 constituents from the
  official SET H2-2026 review PDF (media.set.or.th — authoritative
  point-in-time list, not a mcap derivation); writes
  `data/set100_stocks/<T>.csv`; env overrides for scratch runs.
- `live/set_factor_paper.py`: added `--data/--stocks/--bench/--out`
  args — defaults identical, live OOS job unaffected.
- `research/factor_test.py`: added `--data/--stocks/--bench` args.
- `research/universe_liquidity.py` (new): per-name median turnover +
  top-10 pick share sanity report.
- `docs/reports/2026-12-13-set100-momentum-survivorship.md` +
  `docs/reports/set100-momentum-survivorship-2026-12-13/` (6 summary
  JSONs) + `docs/ssot/jobs/experiments/2026-12-13-set100-survivorship-bound.yml`.

## Result (all on tony-dell exec checkout data; research-only)

SET100 daily OHLCV fetched (105 files incl. 5 index rows; archive
zips reused from /tmp). Same-rules momentum basket rerun
(top10 mom6, monthly, 0.15% cost, 2016-01-04→2026-12-11):

| universe | ret | sharpe | maxdd |
|---|---|---|---|
| SET50 (51) | +183.3% | 0.58 | −39.4% |
| SET100 (100) | +371.6% | 0.74 | −43.0% |
| SET50 liq≥50M full-hist (45) | +56.4% | 0.32 | −39.8% |
| SET100 liq≥50M full-hist (70) | +93.9% | 0.40 | −44.4% |
| SET50 liq≥50M recent (51) | +183.3% | 0.58 | −39.4% |
| SET100 liq≥50M recent (81) | +272.7% | 0.65 | −42.1% |

**Delta is not survivorship inflation** — SET100 does better
(breadth + mid-cap momentum). The real caveat is liquidity: picks
concentrate in thin names (JTS top-10 31.8% of months @ ~5M THB/day);
full-history floor collapses both universes. Residual delisting bias
unbounded (current constituents only) — needs point-in-time
membership + delisted prices to truly bound; noted as follow-up.

## Verify

- Commit b0ce58a on `dispatch/20261213-104457-context-experiments-gold-thb-u`.
- On tony-dell: `data/set100_stocks/` has 105 CSVs;
  `set_factor_paper.py --stocks set100_stocks --bench set100.csv
  --from 2016-01-01` reproduces +371.57%/0.74.
- Card comms posted; live `~/set-eval/paper/*_oos_*` ledgers untouched.

lessons:
- Dispatch worktrees lack the gitignored experiment data — the canonical
  data lives on tony-dell's exec checkout; SSH there works and /tmp zips
  from prior fetches are reusable (saved a 102MB re-download).
- `Path(data) / stocks_sub` accepts an absolute stocks_sub — handy for
  symlinked filtered universes without copying data.
- Full-history median turnover is a misleading liquidity metric for
  long-listed names (par-value era drags it down); compute both
  full-history and recent-window floors before trusting a floor.
- The siamchart archive had 1 corrupt file (set-history_EOD_2018-09-14)
  out of 12,441 — fetch logs `!! skip` and continues; THCOM series ends
  2026-09-25 and MRDIYT only covers from 2025-11.
