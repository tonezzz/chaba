# Data seams — gold-thb-usd-causality

`xau_usd.csv` is the strategy **signal** series (`date,close`). Its
history is a seam between two different instruments.

## xau_usd.csv: Alpha Vantage spot -> GC=F futures (revised 2026-12-13)

- **Original rows**: Alpha Vantage XAU/USD *spot* prints, appended
  by `collect.py` under an append-only (point-in-time) merge — existing
  rows were frozen, so bad ticks could never self-heal. The AV feed
  degraded over time: vs GC=F truth, 187 overlap days diverged >$50
  (concentrated 2024-2026: 19/79/79 by year; scattered earlier:
  2013 x8, 2020 x1, 2023 x1). Worst: 2026-01-30 AV 5335.1 vs GC=F
  4745.1 — GLD-verified that GC=F was correct. Median AV/GC=F ratio
  was 0.99977, i.e. the bulk divergence was stale ticks, not the
  ~0.3-1% spot-vs-futures basis; 493 days still differed >1% of price.
- **Current rows**: close column = GC=F (COMEX gold futures) close on
  every date GC=F trades, sourced from `xau_usd_ohlc.csv`. AV values
  remain only on GC=F-closed days (US holidays/weekends — 1545 rows)
  where no futures bar exists.

### Revision record

- **2026-12-13 (OPS-2298, commit `e785efa4242`)**: close column rebuilt
  from `xau_usd_ohlc.csv` — 3831 rows replaced with GC=F close, 1545
  AV-only rows kept, 47 GC=F-only dates appended through 2026-12-11.
  Verified: |xau_usd close - GC=F close| = 0 on all 3907 overlap dates.
- **Eval impact** (`eval_mtf.py`, 2015->2026-10, realized THB):
  baseline close-fill +47,768 -> +40,023 (-16% — bad prints had
  flattered results); next-open +40,650 -> +42,628 (ordering vs
  close-fill flipped); sellmax5 +46,580 rt3 -> +47,458 rt5. Full
  variant table on card `mtf-trend-overlay-gold-strategy`; checklist
  entry in `docs/kb/point-in-time-backtest.md` section 4.
- **Backup**: pre-rebuild AV file kept at `data/xau_usd_av_backup.csv`
  (also recoverable via `git show e785efa4242^:experiments/gold-thb-usd-causality/data/xau_usd.csv`).

### Known edges

- `xau_usd.csv` starts 2011-06-01 (AV history start);
  `xau_usd_ohlc.csv` starts 2011-01-03. The 103 early-2011 GC=F dates
  were NOT backfilled into `xau_usd.csv` — irrelevant to the 2015+
  eval window.
- Weekend/holiday rows are still AV spot prints carried forward —
  context, not fresh prices.
- `collect.py` now sources BOTH `xau_usd.csv` and `xau_usd_ohlc.csv`
  from GC=F, so new appends are single-instrument. A >15% single-day
  jump warning guards against future bad prints (gold's worst real
  day was ~12%, 2026-01-30).
