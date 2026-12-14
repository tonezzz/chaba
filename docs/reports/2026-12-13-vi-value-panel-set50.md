# VI value panel + first screens — SET50 (card vi-value-investor)

Date: 2026-12-13 · Dispatch: phase-0 children · Host: idc02 worktree,
data pulled from tony-dell exec checkout.

## Deliverables

| Artifact | Path |
|---|---|
| PIT panel builder | `experiments/gold-thb-usd-causality/research/vi_value_panel.py` |
| Screen backtest | `experiments/gold-thb-usd-causality/research/vi_screen_backtest.py` |
| Panel (gitignored data dir) | `experiments/gold-thb-usd-causality/data/set50_factsheets/vi_value_panel.jsonl` — 2,960 rows, 51 tickers × month-ends 2022-01..2026-11 |
| Validation pairs | `…/vi_value_panel.validation.jsonl` |
| Backtest summary | `…/vi_screen_backtest.json` |

## Phase 0 — dataset

One row per (ticker, month-end trading day) joining:

- **Price/mktcap**: daily close from `set50_stocks/*.csv`, shares =
  `paidupCapital/par` (verified == marketCap/price on all highlight
  rows; constant over history — corporate actions NOT applied, PB is
  approximate for serial issuers).
- **Fundamentals (PIT)**: audited filing XLSX statements
  (`xlsx_panel.jsonl`) usable only from SET disclosure date
  (`filing_urls_pre2023.jsonl`); latest filed version per
  (period-end, coverage) wins → restatements handled.
- **TTM flows**: `np_ttm`, `rev_ttm`, `rev_ttm` year-ago,
  `ocf_ttm` via a single-quarter solver (`solve_sq`) that handles the
  three Thai filing conventions found in the data — single-quarter
  (`Q1..Q4`), YTD (`6M`/`9M`), FY (`Q9`@Dec) — plus `("A",qe)`
  ambiguous `Q9`-fallback obs resolved by revenue-plausibility
  (`resolve_coverage`; only ~17 IS/CF obs affected, CF inherits the
  IS decision per filing). Balance sheet is point-in-time at latest
  filed period end.
- **Dividends**: `dps_ttm` = cash divs with ex-date in trailing 366d
  (`stock_divhist`, coverage from 2021-02 → DY reliable ~mid-2022+).
- **Derived**: `pe, ey, pb, book_yield, bvps, dy, roe_ttm, roa_ttm,
  lev_assets, lev_equity, ocf_to_ni, rev_growth_yoy`.

### Validation vs Wayback official ratios (valuation_panel.jsonl)

| metric | n | median \|rel err\| | p90 |
|---|---|---|---|
| PE | 142 | 8.9% | 42.9% |
| PB | 156 | 6.0% | 20.8% |
| DY | 139 | 3.8% | 35.3% |

Residual error sources: official ratios use latest-filed-at-capture
vs our month-end snapshot lag (≤45d allowed), share-count drift
(corporate actions), and CCET-class filing-scope inconsistencies.

**Known-bad**: CCET filings mix scopes (FY rev ~4B vs "9M" rows
~103-113B) — its PE reads 180-310 vs official ~25. Exclude or fix
parser scope detection before trusting CCET signals.

## Phase 1 — screen definitions

All ranks are cross-sectional percentiles within each month-end
(PIT-safe). `pXX` = percentile of that field across names with data.

| screen | rule | intent |
|---|---|---|
| `cheap_triple` | ey≥p66 AND pb≤p34 AND dy≥p66 | cheap on all three axes |
| `ey_value` | ey≥p66 AND roe_ttm≥8% | high EY, still profitable |
| `div_cash` | dy≥p66 AND dy≥3% AND ocf_to_ni≥0.8 | real yield, cash-covered |
| `qual_value` | roe_ttm≥p66 AND ey≥p50 AND rev_growth>0 | quality at reasonable price |
| `cheap_book` | book_yield≥p66 AND lev_equity≤p66 | cheap book, not distressed |
| `ew_univ` | all names with panel row | control (equal-weight effect) |

Backtest: month-end rebalance, equal weight (max 15, top by primary
metric), 0.15% turnover cost, prices from `set50_stocks`, benchmarks
SET50 index + equal-weight universe. Window **2023-02..2026-11**
(panel coverage bound; survivorship caveat — current constituents
only, `set-pit-constituents` still backlog).

## Phase 2 — first results

| screen | tot% | CAGR% | Sharpe | maxDD% | vs SET50 | avgN |
|---|---|---|---|---|---|---|
| cheap_triple | +50.2 | 11.7 | 0.83 | -14.8 | +49.9 | 7.6 |
| div_cash | +42.3 | 10.1 | 0.75 | -18.2 | +42.0 | 11.3 |
| ey_value | +23.9 | 6.0 | 0.48 | -23.7 | +23.6 | 12.7 |
| qual_value | +13.9 | 3.6 | 0.30 | -27.8 | +13.6 | 4.6 |
| cheap_book | -0.4 | -0.1 | 0.09 | -33.5 | -0.7 | 11.4 |
| ew_univ | -7.7 | -2.1 | -0.04 | -32.1 | -8.0 | 14.7 |
| SET50 | +0.3 | 0.1 | 0.08 | -31.9 | — | — |
| EW_UNIVERSE | -4.5 | -1.2 | 0.00 | -34.9 | -4.8 | — |

Per-year total return %:

| year | cheap_triple | div_cash | ey_value | qual_value | cheap_book | ew_univ | SET50 |
|---|---|---|---|---|---|---|---|
| 2023 | -0.5 | -4.4 | -1.1 | 0.0 | -3.2 | -11.3 | -12.7 |
| 2024 | -0.4 | -0.3 | -5.3 | -0.6 | -16.2 | +11.6 | +3.5 |
| 2025 | +30.3 | +19.0 | +1.4 | -10.0 | -4.4 | -25.7 | -7.8 |
| 2026 | +16.3 | +25.4 | +30.5 | +27.3 | +28.4 | +25.5 | +20.3 |

### Read

- `cheap_triple` and `div_cash` beat buy-hold on total return,
  Sharpe and maxDD — but the edge is concentrated: cheap_triple was
  flat 2023-24, did all its work in 2025 (+30.3% vs SET50 -7.8%),
  and lagged in the 2026 rally (+16.3% vs +20.3%). Value screens
  trailing in momentum years is expected; the open question is
  whether 2025 was regime or edge.
- `cheap_book` alone is a value trap (negative until 2026) — book
  yield needs an earnings/dividend confirm, which cheap_triple has.
- `qual_value` holds ~4.6 names — too concentrated to trust; the
  roe_p≥p66 + ey≥p50 + growth>0 intersection is rare in SET50.
- Latest cheap_triple holdings (2026-11): BCP, PTT, TLI — currently
  only 3 names; div_cash holds 14 (ADVANC, BCP, TLI, PTT, SCB, BH,
  PTTEP, TISCO, HMPRO, LH, TU, CRC, KBANK, TTB).

## Caveats / next steps

- **Survivorship**: universe = today's 51 SET50 names; delisted names
  absent → returns biased up. `set-pit-constituents` (backlog) is
  the fix.
- **Window**: ~3.8y, one macro regime; filing history caps TTM
  coverage at ~mid-2023 (5y enum limit on pre-2023 backfill card).
- **Shares constant**: no corporate-action adjustment → PB/BVPS drift
  for bonus-issue-heavy names.
- **CCET**: exclude pending parser scope fix.
- **Next**: longer window via forward factsheet collection
  (set50-factsheet-forward-collect running), PIT constituents,
  turnover/liquidity gate on screens (set-factor-paper-liqgate
  pattern applies), paper-trade the winning screen.
