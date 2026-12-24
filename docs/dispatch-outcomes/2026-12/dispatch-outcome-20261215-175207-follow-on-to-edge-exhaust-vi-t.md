# Dispatch outcome — edge-exhaust-total-return-prices (OPS-2569)

## What changed

- `scripts/vi-th-pit-book.py`: new `--price-mode {raw,tr}` (default
  `raw`, behavior unchanged), `--tr-proxy-yield` (default 0.04), and
  `--baseline <json>` (diffs the run against a prior results JSON and
  adds a delta section to the markdown). `tr_price_frame()` builds a
  per-symbol total-return index on the PIT calendar: Yahoo adjclose
  pct_change where the bar cache carries a *real* adjustment
  (adj != close — Yahoo emits adj==close for names with no corp
  actions), raw-close returns grossed up by the flat proxy yield
  `(1+r_raw)*(1+y)^(1/252)-1` everywhere else (no-bars names,
  pre-coverage head days, non-adjusting names). Delist freeze kept —
  TR returns stop at each symbol's last raw PIT row. Scoring, MOS/IV
  gates and selections are untouched (verified: 0 selection diffs vs
  raw across all 4 canonical sims).
- Reports (all committed):
  - `docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.{md,json}`
    — the acceptance deliverable: canonical side-by-side table, full
    delta-vs-raw section, per-symbol TR coverage table, parameter grid.
  - `vi-th-pit-book-raw-2026-12-15.{md,json}` — same-session raw
    re-run (the A/B baseline; reproduces the committed
    `vi-th-pit-book-2026-12-15` run within ≤0.35pp on every cell).
  - `vi-th-pit-book-tr-np-2026-12-15.{md,json}` — proxy=0 sensitivity.

## What was found

- **Raw closes were badly biased, exactly as carded.** TR marking
  lifts EVERY canonical cell's absolute return and excess — the
  selector tilts toward dividend payers so raw prices understated the
  book more than the bench:

  | cell | raw total | TR total | raw excess | TR excess | raw Sharpe | TR Sharpe |
  |---|---|---|---|---|---|---|
  | pit:v1abs | -22.2% | -0.2% | +3.5pp | +10.4pp | -0.21 | +0.09 |
  | pit:rank | +7.5% | +36.4% | +33.2pp | +47.0pp | +0.18 | +0.48 |
  | cur80:v1abs | +27.2% | +61.8% | +19.7pp | +32.2pp | +0.39 | +0.70 |
  | cur80:rank | +21.1% | +56.6% | +13.6pp | +27.1pp | +0.34 | +0.68 |

  PIT bench -25.7%→-10.6%, current80 bench +7.4%→+29.5%. Grid mean
  excess delta +9.8pp (32 cells), canonical-cell deltas +6.9pp
  (v1abs) / +13.8pp (rank). Survivorship bound on excess: v1abs
  16.3→21.8pp, rank -19.5→-19.9pp; abs-ret gap v1abs 49.4→62.0pp.
- **Worse than dividends: unadjusted par/split breaks.** siamchart
  raw DELTA is on a ~10x stale scale for 2022 (close ~474 vs Yahoo
  ~47 post-adjustment) → raw series shows -57% where TR is +341%.
  THAI/BANPU-style single-day +200% jumps noted in the parent run
  are the same class of corruption. The TR layer fixes these via
  Yahoo adj where covered.
- **Coverage is good where it matters.** 130/149 union names fully
  Yahoo-adjclose; 3 partial (TIDLOR/GULF — Yahoo bars start at their
  2025 IPOs; SCB — 71-day head gap, the ONLY selected name off full
  coverage, 5 selections). 16 names proxy-priced: the 11 that 404 on
  Yahoo chart API entirely (DTAC, INTUCH, KEX, MAKRO, SABUY, THCOM,
  BPP, BSRC, ESSO, STARK, STEC — verified genuine Yahoo gaps, not
  throttling: serial retry + query1/query2 both 404) plus AAV, BYD,
  JTS, MONO, NEX whose Yahoo adj==close (no corp actions). None of
  the 16 were ever selected into a canonical book — they only move
  the EW bench.
- **Proxy assumption is immaterial.** tr-np (proxy=0) leaves every
  book number identical (books hold only Yahoo-adj names) and moves
  benches ≤0.5pp — conclusions don't hinge on the 4% guess.
- Kill/promo read unchanged in kind: no PIT leg trips the
  book-level kill criterion; current80:v1abs still shows the
  trailing-bench-deficit caution (1 quarter under TR vs 3 raw —
  worth noting the streak shortened).

## How to verify

- `python3 scripts/vi-th-pit-book.py --price-mode tr --tr-proxy-yield
  0.04 --out-prefix vi-th-pit-book-tr --baseline
  docs/reports/edge-exhaust/vi-th-pit-book-raw-2026-12-15.json`
  (needs the gitignored caches: `experiments/.../data/set_pit_stocks`
  + `data/vi-backtest` Yahoo caches + `data/vi-score` zip — pulled
  from tony-dell exec checkout this session; `--refresh` refetches).
- Selections identical raw-vs-TR: compare `selections` blocks in the
  two JSONs (verified 0 diffs).
- Card comms posted on `edge-exhaust-total-return-prices`.

## Notes for next time

- mn01 has no pandas; usable venv:
  `dispatch-wt-20261213-130637-*/experiments/gold-thb-usd-causality/.venv/bin/python`
  (that worktree may be GC'd — recreate with pip install pandas numpy
  if gone).
- Yahoo chart API genuinely lacks 11 current .BK tickers (incl.
  DTAC/INTUCH/KEX/MAKRO/SABUY) — timeseries endpoint still serves
  their fundamentals, so they score fine but can't get adjclose.
- set_pit_stocks raw closes contain par-value scale breaks (DELTA
  ~10x) — worse than the dividend understatement; any future raw-price
  consumer of this feed needs the same TR layer or a scale audit.

lessons:
- Yahoo chart API 404s are symbol-specific, not throttling — verify with a serial retry + query2 host before assuming rate-limit; timeseries and chart endpoints have different coverage (.BK fundamentals exist where prices 404).
- set_pit_stocks raw closes have par-value scale breaks (DELTA ~10x stale scale) on top of unadjusted dividends — TR correction changes absolute returns by +22 to +35pp, far bigger than the ~4%/yr yield estimate suggested.
- A total-return price layer can be A/B-clean if selections don't depend on the price frame: keep scoring/MOS on raw prices, swap only the mark-to-market frame, and assert zero selection diffs between runs.
- Dispatch worktrees on mn01 lack all gitignored caches — pull set_pit_stocks + vi-score zip from tony-dell exec checkout via rsync; system python3 has no pandas, reuse an existing experiments .venv.
