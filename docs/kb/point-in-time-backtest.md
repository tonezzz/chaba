# Point-in-Time (PIT) Backtest Checklist

A backtest is point-in-time when every decision at time *t* uses only
information that existed and was knowable at *t*. Violations inflate
results silently — a published naive-MTF-join study showed Sharpe
0.33 → 2.06 purely from look-ahead. Run this checklist before trusting
any backtest number in the trading labs
(`experiments/gold-thb-usd-causality/`).

## 1. Causal features

- [ ] Every feature at bar *t* uses only bars ≤ *t* (trailing
      `pct_change`, `rolling`, `median` — never centered, never
      `shift(-k)`).
- [ ] Resampled higher-timeframe bars are usable only **one bar after
      their period closes** — a weekly bar closing Friday is not known
      until after Friday's close. `live/mtf.py` implements this; see
      lesson `Education:Multi-Timeframe Trend Analysis (MTFA)`.
- [ ] Joins across series use bar **close time**, not bare date
      `ffill`, when the signal horizon is shorter than ~1 week.
      Cross-asset timezone caveat: SET closes 16:30 ICT, GC=F settles
      later — daily `ffill`-on-date pairing is an assumption, acceptable
      for 6m momentum, not for fast signals.

## 2. Execution realism

- [ ] Default fill convention is **signal-close** (you transact at the
      print that generated the signal) — mildly optimistic, uniform
      across variants so *relative* rankings survive.
- [ ] For absolute-return claims, re-run with `--fill next-open`:
      - `research/set_backtest.py --fill next-open` — SET indices
        (signal close *i* → fill open *i+1*; verified by telescoping).
      - `live/paper_trade.py --fill next-open` — gold lab; needs
        `data/xau_usd_ohlc.csv` (GC=F OHLC, maintained by collect.py).
        Deferred-fill state machine: signal pends, fills at next
        session's open; `pos`/`mtm` show the true economic state.
      - `research/backtest.py` (gold directional) — close-only, not
        yet ported.
- [ ] Measured close-fill optimism (2026-12-13): SET family table —
      no ranking flips, MAI dual-mom+mtf-g0 sharpe 0.54→0.55 under
      next-open. Gold lab 2015→2026-10 — realized P&L ~15% hot under
      close-fill (+47.8k → +40.6k THB baseline); all variant rankings
      preserved.
- [ ] Cost per side is applied per transition (currently 0.15% —
      ETF-like friction; revisit if the instrument becomes a
      single-stock or thin ETF).
- [ ] Live paper ledgers (`live/paper_trade.py`,
      `live/set_paper_trade.py`) mark close-to-close — correct for
      *signal-quality* tracking; treat their absolute P&L as
      close-fill convention, not tradable fills.

## 3. Universe / survivorship

- [ ] Index-level backtests (SET, SET50, MAI…) are immune — the index
      level exists regardless of constituents.
- [x] **Stock-level backtests are NOT** — they require point-in-time
      constituent lists (who was in SET50 on date *t*, not today) AND
      delisting returns, or results are inflated by construction.
      RESOLVED 2026-12-13 (OPS-2289): `data/set_constituents_pit.csv`
      + `live/set_constituents.py` give effective-dated SET50/SET100
      membership 2005-01-01 → 2026-12-31 from the official SET
      semi-annual review documents (all 55 files on the
      constituents-list page, parsed by
      `live/parse_set_index_reviews.py`, emitted by
      `live/build_set_constituents_pit.py`). See notes below.
- [ ] Corporate actions: splits/bonus issues must be adjusted or the
      price series is fictional around ex-dates. The siamchart stock
      CSVs are RAW closes — adjust via SET corp-action events
      (`data/set50_factsheets/api/<T>/stock_corpaction.json`,
      caType XS/XR/XB + XD dividends, xdate = ex-date) before computing
      returns; coverage today is the 52 fetched tickers only —
      delisted/removed names need an API backfill.

### PIT constituents — usage notes (OPS-2289)

- Query: `members_on("SET50", "2015-05-15")` or
  `python3 live/set_constituents.py members SET50 2015-05-15`.
- CSV columns: `index,symbol,valid_from,valid_to,source_file,published`.
  One row per member per roster interval; mid-period "revised"/"update"
  review docs split intervals at their publication date (never
  earlier — publication is the knowable boundary).
- Coverage: SET50 + SET100, 2005-01-01 → 2026-12-31, contiguous
  semi-annual periods. SET50 ⊂ SET100 holds except one source-data
  artifact: SCIB appears in the SET50 but not the SET100 sheet of the
  H1-2005 XLS (SET's own file; kept verbatim).
- Ticker aliases normalized at emit time: era "1" → "TRUE" (the two
  labels were used interchangeably across 2005-2010 files). Era
  tickers like `M`, `U`, `S`, `CP7-11`, `TT&T`, `N-PARK` are real
  symbols — join to price files by exact symbol.
- **MAI index is NOT in this table** — it is a composite index over
  ALL mai-listed common stocks (excl. >3-month suspensions), not a
  reviewed list; membership = the mai listed universe (IPO/delist/
  market-migration calendar). No MAI per-stock price data exists in
  the lab yet — a MAI stock-level backtest needs that universe +
  prices first.
- **Delisting / terminal return**: index removal ≠ delisting, and the
  review docs carry no delist prices. Convention: a member's price
  series ends at its last traded close (siamchart archive); use that
  as the terminal mark. Members removed while still listed keep
  trading — only their index membership ends. For true delistings
  (mergers e.g. ATC+RRC→PTTAR 2008, ticker changes) the successor
  ticker continues the price history; map via the review docs'
  Inclusion/Exclusion notes and `remap_predecessor_tickers.py`.
- **Weights**: review docs publish rosters + sector only, no weights.
  For cap-weighted approximations compute weights from member prices
  × shares (or use SET index-level returns for the benchmark leg).

## 4. Data integrity

- [ ] Prices are split/dividend adjusted as needed for the horizon.
- [x] **Frozen bad prints** — RESOLVED 2026-12-13 (OPS-2298):
      `xau_usd.csv` held ~180 divergent closes (Alpha Vantage stale
      ticks vs GC=F truth; GLD-verified on the 2026-01-30 crash).
      Rebuilt close column from `xau_usd_ohlc.csv` (GC=F); AV values
      kept only on GC=F-closed days (US holidays/weekends). Result:
      baseline realized P&L revised +47.8k → +40.0k THB — the bad
      prints were *flat[tering]* the backtest. Lesson: append-only
      collectors need periodic reconciliation against an independent
      source.
- [ ] Missing bars are halts/hole days, not silently ffilled through —
      check `ffill` limits on thin series.
- [ ] Fundamentals (if ever used) are as-of: restated values leak the
      future; use first-published values only.

## 5. Statistical discipline

- [ ] Every added variant (vol overlay, MTF gate, sell-cap…) is a
      trial — in-sample best-looking results are hypothesis-generating
      only. Deflated-Sharpe / trial-count discipline applies.
- [ ] The OOS paper ledgers are the ground truth: daily signals logged
      on data that existed that day. Prefer them over any in-sample
      refinement.
- [ ] Minimum evidence before a v2 spec: a full OOS window, not a
      handful of trades (15 in-sample roundtrips proved nothing about
      the gold sell-cap).

## Where this lives

| Harness | PIT status |
|---|---|
| `research/set_backtest.py` | causal features ✓, `--fill next-open` ✓, index-level ✓ |
| `live/paper_trade.py` + `eval_mtf.py` | causal ✓, `--fill next-open` ✓ (needs xau_usd_ohlc.csv), OOS ledgers live |
| `research/backtest.py` (gold) | causal ✓, close-fill only — next-open not ported |
| `live/*_paper_trade.py` | OOS signal ledgers, close marks — ground truth for signals |
| `live/mtf.py` | HTF one-bar lag ✓ |
| `data/xau_usd.csv` | rebuilt 2026-12-13: close column now GC=F-sourced (OPS-2298); AV spot kept only on GC=F-closed days |
| stock-level work | SET50/SET100 PIT constituents landed (OPS-2289): `data/set_constituents_pit.csv` + `live/set_constituents.py`; delist returns + CA adjustment still consumer-side |
