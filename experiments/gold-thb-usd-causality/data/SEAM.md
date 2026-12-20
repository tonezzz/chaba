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
  from GC=F via ONE shared fetch, so new appends are single-instrument
  and cannot diverge. The >15% single-day jump check REJECTS the row
  for the xau pair (gold's worst real day ~12%, 2026-01-30) and stays
  warn-only for other series (VIX/GDX/HG move that much legitimately).

## usd_thb.csv / usd_eur.csv: Yahoo FX Friday hole -> FRED fixings (2026-12-14)

- **Hole**: for every FX week 2026-08-28 -> 2026-10-23 (9 Fridays),
  Yahoo served THB=X and EURUSD=X with NO Friday-session bar — and a
  different timestamp convention (23:00 UTC same-day vs the usual
  00:00 UTC), which also produced Sunday-dated rows for the
  new-week-open session (kept: they are real bars, just not mergeable
  with xau's calendar). Self-healed ~2026-10-24; cause unknown
  (vendor-side).
- **Impact before repair**: `load()` merges xau x thb on date, so all
  9 Fridays dropped out of the eval df. Post-repair re-run of the full
  `eval_mtf.py` variant grid (both fills): every variant's pnl/rt/trades
  identical to pre-repair — the hole sat inside holding periods, never
  on a signal date.
- **Repair**: 9 Friday rows inserted per file from FRED fixings —
  `usd_thb.csv` flat OHLC at DEXTHUS (THB per USD noon buying rate),
  `usd_eur.csv` close = 1/DEXUSEU (file stores USD->EUR). FRED fixing
  vs Yahoo ~7pm-ET close basis ~0.1-0.3%; treat these 9 rows as
  FRED-sourced. `collect.py`'s append-only merge will never overwrite
  them (existing rows frozen) and Yahoo has no conflicting bar to
  append anyway.
- **Guard gap**: the OPS-2336 reject guard catches bad prints, not
  missing days — a repeating weekly hole is silent. Stale-file warning
  added 2026-12-14; weekday-pattern coverage check carded as follow-up.
- **Auto-fill (2026-12-14, OPS-2366)**: `collect.py` now self-heals FX
  holes — after the Yahoo merge, any weekday in the trailing 120d that
  FRED has a fixing for but the file lacks gets a flat row
  (FRED_FX map; usd_eur direction handled by `convert`). Every run also
  reconciles file rows vs the fixing and WARNs on |div| > 1%
  (FRED_RECON_TOL) — catches frozen bad prints too. Fills are NOT
  guarded by the >15% jump check (fixings are reference-grade) and do
  NOT displace Yahoo rows (existing rows stay frozen); a Yahoo row
  rejected by the bad-print guard is not silently FRED-replaced —
  absent-day fill only.

## usd_thb_extended.csv (2026-12-14, jump-hazard THB-leg extension)

- **What**: USDTHB (THB per USD) 1991-06-21 -> 2026-12-11, 9,065 rows.
  FRED DEXTHUS (noon buying rates) for 1991-06-21..2003-11-28, Yahoo
  THB=X (usd_thb_x_full.csv) from 2003-12-01. Built for
  research/jump_hazard.py --leg thb so XAU/THB labels reach the
  1997 baht crisis (USDTHB 24.5 -> 32+ in July 1997; XAU/THB printed
  +20.9% on 1997-07-02).
- **Seam**: single splice at 2003-11-28/12-01. FRED vs THB=X basis on
  the Dec-2003 overlap ~0.1-0.4% (different fixing times) — same
  convention as the xau_usd_spliced GC=F seam; returns-level noise
  only at the boundary.
- **Consumer**: load_thb_leg() prefers this file, falls back to
  usd_thb_x_full.csv. Regenerate: FRED DEXTHUS via fredgraph.csv +
  concat THB=X tail (script pattern in collect.py fetch_fred; needs
  `requests` — FRED tarpit-drops stdlib urllib).
