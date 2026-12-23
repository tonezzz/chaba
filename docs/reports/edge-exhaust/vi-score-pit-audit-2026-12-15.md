# VI/US scorer point-in-time (lookahead) audit — 2026-12-15

Card `edge-exhaust-vi-score-pit-audit` (AUD-2539). Read-only audit of
`scripts/vi-score.py` (TH) and `scripts/vi-us-score.py` +
`scripts/vi-us-edgar.py` (US). No scorer changes made.

**Question:** if the scorer uses data before it was public, every
backtest number built on it is inflated. Verdict per input field below.

## Verdict summary

| Path | Fundamentals keying | Live-score PIT | Backtest/PIT-mode PIT | Bottom line |
|---|---|---|---|---|
| US (EDGAR) | `filed` = SEC acceptance/filing date — verified vs submissions API | clean | **suspect**: `--asof` filters facts only; price + Yahoo fill stay "today" | fundamentals clean; `--asof` mode mixes timeframes |
| TH (Yahoo) | `asOfDate` = fiscal period end; **no filed date in payload** | clean (Yahoo only serves filed data; latest FY2025, ~8mo stale not future) | **exposed**: period-end keying inflates scores up to **+20.7 pts** at FY boundaries; the repo's own backtests already apply a 150d lag | scorer itself has no PIT mode; safety lives entirely in vi-backtest's lag convention |
| Prices | raw `close`, unadjusted | clean for score inputs (current quote/last close) | unadjusted closes distort trend metrics (splits); `vi-us-score --asof` ignores asof for price entirely | see table |

## 1. EDGAR path — fundamentals ARE keyed on filing date (clean)

Code audit (`scripts/vi-us-edgar.py`):

- `_filed_ok()` (l.286) is the **only** availability gate: `e["filed"] <= asof`.
  `filed` is SEC's filing date — verified below to equal the accession's
  `filingDate`/`acceptanceDateTime` date.
- `annual_series()` (l.293) filters entries through `_filed_ok` **before**
  any period logic; dedup per `(start,end)` keeps the latest `filed`
  ≤ asof → as-filed approximation (10-K/A amendments handled correctly).
- `end` (fiscal period end) is used only for: duration-span filter
  (330–380d), instant `fp=='FY'` filter, dedup keys, and `latest()`/
  `avg_last()` selection — all *after* the filed filter. **No code path
  keys availability on period end.**
- Only ANNUAL facts are used (no 10-Q quarterly series) → at score time t
  the fundamentals are the last *filed* FY — stale-safe, never ahead.

Sample check — 5 tickers (AAPL, MSFT, XOM, WMT, KO), latest FY fact per
concept vs `data.sec.gov/submissions`:

| Sym | Concept | Period end | `filed` | Lag (d) | Source form | filed == filingDate == accDate |
|---|---|---|---|---|---|---|
| AAPL | revenue/ni/equity/ocf | 2026-09-26 | 2026-11-03 | 38 | 10-K | yes (20/20 facts) |
| MSFT | revenue/equity/ocf | 2026-06-30 | 2026-07-29 | 29 | 10-K | yes |
| MSFT | ni | 2026-06-30 | 2026-10-21 | 113 | **DEF 14A** | yes |
| XOM | revenue/equity/ocf | 2025-12-31 | 2026-02-18 | 49 | 10-K | yes |
| XOM | ni | 2025-12-31 | 2026-04-08 | 98 | **DEF 14A** | yes |
| WMT | revenue/equity/ocf | 2026-01-31 | 2026-03-13 | 41 | 10-K | yes |
| WMT | ni | 2026-01-31 | 2026-04-23 | 82 | **DEF 14A** | yes |
| KO | all four | 2025-12-31 | 2026-02-20 | 51 | 10-K | yes |

Notes:
- `filed` == `filingDate` == `acceptanceDateTime` date on every checked
  fact. companyfacts also carries facts first disclosed in DEF 14A
  proxies (NI rows above) — `filed` still equals that filing's public
  date, so PIT filtering remains correct.
- Global check: no fact with `filed` > today in any of the 5 caches.
- Minor: `filed` is date-granular; a fact filed on the asof date is
  included regardless of acceptance time-of-day. Negligible for daily
  scores.
- Minor: `annual_series_unfiltered` fallback (filers that don't tag
  `fp`) dedupes per `end` by list order, not by `filed` — last entry
  wins; companyfacts returns entries ~filed-ascending so this is
  approximately right but not guaranteed.
- Documented caveat (already in `vi-us-extension-2026-12-14.md` §1.5):
  companyfacts keeps **latest-restated** values per (start,end). With
  `asof` this is the correct "latest public restatement as of that
  date"; strict as-first-reported PIT needs SEC Financial Statement
  Data Sets.

## 2. TH path — Yahoo timeseries, keyed on period end; no filed dates

`vi-score.py` does **not** read SET factsheet/XLS. Fundamentals come
from Yahoo `quoteSummary` (current snapshot) +
`fundamentals-timeseries` (`asOfDate -> value`, annual types only).
The timeseries payload carries **no filing/publication date** — the
only date is `asOfDate` = fiscal period end.

SET deadlines (set.or.th periodic-disclosure + SEC Thor.44/2556):
- Quarterly reviewed financials: **45 days** after quarter end.
- Annual audited financials: **2 months** (3 months if Q4 reviewed
  statements bundled); Form 56-1 One Report: 3 months.

So the card's "~45-60d" figure fits *quarterly* reports; the scorer
consumes *annual* types where the true deadline is ~60–90 days, plus
Yahoo ingestion lag (days–weeks, unobservable). Effective annual
availability ≈ period_end + ~60–120d; the 150d convention used by
vi-backtest/vi-evaluate/vi-flags-backtest is safely conservative.
A 60d lag is **not** sufficient for TH annual data (see §5).

Current-score cleanliness (verified live 2026-12-15, 14 names):
max `asOfDate` = 2025-12-31 for 13 names (AOT.BK 2025-09-30, Sep FY) —
i.e. FY2025 annuals, filed ~Mar–Apr 2026. **No future-dated or
unfiled periods appear**; the data is ~8 months stale, which is the
conservative direction. `fetch_fundamentals` cache has **no TTL** —
`vi-score.py` itself never refetches without `--refresh`;
`vi-paper.py` guards this with `--fund-max-age 75` (default).

## 3. Price / IV inputs

| Consumer | Price source | Semantics at score time t | Verdict |
|---|---|---|---|
| `vi-score.py` (TH+US legs) | `summaryDetail.regularMarketPrice` → `financialData.currentPrice` fallback | current quote at fetch (delayed for .BK) | clean for live scoring; no historical mode exists |
| `vi-us-score.py` | `bars[-1].c` from `candle-backtest.fetch_bars` (Yahoo chart `quote.close`) | last daily bar — during US hours this is the *partial* current bar, after close the last close | clean-ish live; **broken under `--asof`** (see below) |
| `vi-us-score.py --asof` | same, `fetch_bars(sym, "2025-06-01", today)` — end is **always today**, and the window doesn't even cover 2024 asofs | fundamentals as of `asof`, price as of *today* | **suspect — lookahead in PIT mode** |
| `vi-us-score.py` Yahoo fill | `yahoo_secondary`: sector, shares, heldPercentInsiders/Institutions | current snapshot, **no PIT variant** | clean live; lookahead under `--asof` |
| trend metrics (`vi-score.py` only) | `fetch_bars` raw `close` — **unadjusted** for splits/dividends (candle-backtest.py l.26) | SMA200/200w, VI, ADX computed on unadjusted history | suspect for names with corporate actions — but trend fields are dossier/Layer-2 only, **not** score/gate inputs |
| marks/returns (`vi-paper.py`, `vi-us-paper.py`, `vi-backtest.py`) | adjclose (total return) | correct | clean — documented re-basing caveat |

IV itself (`intrinsic_value`) is fundamentals-only (owner earnings /
req yield); price enters via `m["price"]` denominators and the MOS
gate `px <= 0.77*iv` — consistent "now" semantics in live runs.

## 4. Lookahead-exposure table

| Input field | Source | Timestamp used | True public availability | Lag (d) | Verdict |
|---|---|---|---|---|---|
| US: revenue, NI, opinc, gross, cost_rev | EDGAR companyfacts us-gaap | `filed` ≤ asof (or latest) | filing acceptance date | 29–113 (verified) | **clean** |
| US: equity, assets, debt parts, cash | EDGAR companyfacts (instants, fp=FY) | `filed` | filing date | ~40–110 | **clean** |
| US: OCF, capex, D&A, int_exp, RD, div_pd, shares_wavg, dei shares, EPS | EDGAR companyfacts | `filed` | filing date (any form incl. 14A) | ~40–110 | **clean** |
| US: sector, shares fallback, held_insiders/institutions | Yahoo quoteSummary | fetch time (no PIT) | now | n/a | clean live / **suspect under --asof** |
| US: price | Yahoo chart last close | today (ignores asof) | now | n/a | clean live / **suspect under --asof** |
| US: fundamentals *values* | companyfacts latest-restated | latest `filed` | as-known-now | — | clean live; restatement leak only in as-filed backtests (documented) |
| TH: all annual series (NI, FCF, OCF, equity, debt, cash, EBIT, opinc, int_exp, capex, RD, revenue-v2, goodwill, NPPE) | Yahoo fundamentals-timeseries | `asOfDate` = **period end**, no filed date | filing + Yahoo ingest ≈ end+60–120d (annual) | ~60–120 | clean live / **suspect if keyed on asOfDate in backtests** |
| TH: trailing_pe, forward_pe, price_book, dividend_yield/rate, div5y, market_cap, shares | Yahoo quoteSummary | fetch time | now | n/a | clean live / no PIT exists |
| TH: held_insiders/institutions | Yahoo quoteSummary | fetch time | now | n/a | same |
| TH/US: price (score) | quoteSummary current / last bar | now | now | 0 | clean |
| TH/US: trend metrics (SMA/VI/ADX) | raw closes, unadjusted | bar dates ≤ now | traded prices | 0 | **suspect** on splits (dossier fields only) |
| Universe membership (both) | current constituents / current-year turnover | now | now | n/a | survivorship caveat — documented in vi-us-universe.py + vi-backtest.py |

## 5. Quantification — re-scored 2024–2025 samples

Method (harness run from this worktree, read-only; arms differ ONLY in
fundamentals availability — price and all snapshot fields held fixed):

- **US**: 14 overlap names (AAPL MSFT JPM GS XOM NEE WMT UNH KO PG CAT
  ADBE HD V) × 6 quarter-end asofs (2024-06-28 … 2025-09-30).
  `pit` = production `--asof` semantics (filed ≤ asof);
  `naive` = monkeypatched `_filed_ok` → `end <= asof` (period-end
  keying, today's restated values — worst case).
- **TH**: 14 SET names (PTT AOT KBANK DELTA CPALL ADVANC CPN HMPRO BBL
  KTB TOP RCL SPALI SIRI) × 7 dates (2024-02-29 … 2025-06-30).
  `naive` = asOfDate ≤ date; `lag60`/`lag150` = asOfDate+lag ≤ date
  (vi-backtest convention = 150d).

### US results (v1 score, 84 name-dates)

- mean Δ(naive−pit) = **+0.40**, median 0.00, mean|Δ| = **0.70**,
  max|Δ| = **7.43** (CAT 2024-12-31). v2: mean|Δ| 0.39, max 6.31.
- **Zero gate flips** in the sample.
- Divergence is event-driven, not uniform: biggest at fiscal
  year-ends (2024-12-31 mean|Δ| 2.00) and for restatement-prone names —
  CAT mean|Δ| 6.27 across *all* dates (naive sees later-filed
  restatements/re-reports of older periods, e.g. ni_avg3 2.4B→9.3B),
  GS/UNH/NEE/XOM/JPM/KO ~0.3–0.9, mega-caps ~0.
- Direction is **not** uniformly inflating: naive scored *lower* than
  pit for XOM/NEE/UNH/KO at 2024-12-31 (the just-ended FY was weak).
  Lookahead leaks information, not a direction.

### TH results (98 name-dates)

| Score date | naive − lag150 mean | max\|Δ\| | Reading |
|---|---|---|---|
| 2024-02-29 / 04-30 | −1.35 | 11.9 | lag150 drops FY2023 (not yet "published"); direction varies |
| 2024-06-30 | 0.00 | 0.0 | both arms on FY2023 |
| **2024-12-31** | **+15.45** | **20.67** | naive includes FY2024 on its last day — ~3 months before filing |
| **2025-02-28 / 04-30** | **+14.03** | **20.67** | same window, still inside the filing lag |
| 2025-06-30 | 0.00 | 0.00 | converged |

- naive − lag60: mean|Δ| 4.01, max 20.67 — **a 60d lag leaves the
  year-end lookahead almost fully intact** for TH annuals (matches the
  ~2–3 month SET annual deadline + ingest lag). The task's "~45-60d"
  figure is the *quarterly* deadline; annual needs ~120d+.
- Rank deltas (naive vs lag150): TH mean|Δrank| 1.24, max 7;
  US mean|Δrank| 0.62, max 5 — material at the top-of-book boundary.
- Driver components at year-end (e.g. RCL 2024-12-31):
  earnings_consistency 0.20→0.88, profitability 0.23→0.71,
  valuation 1.00→0.89 — the unfiled FY's profitability enters every
  consistency/average leg at once.

**Interpretation:** the *live* scorers are clean — every production
consumer (vi-paper quarterly refresh, vi-us-paper weekly refresh,
vi-backtest/vi-evaluate/vi-flags-backtest) either scores "now" or
applies the 150d publication lag. The exposure is concentrated in:

1. `vi-us-score.py --asof` / `vi-us-paper.py --asof` — PIT fundamentals
   paired with **today's price** and **today's** Yahoo insider/shares/
   sector fill (and a bar window that doesn't reach 2024). Any
   historical score produced this way is lookahead-contaminated.
2. Any future/hypothetical TH backtest keyed on `asOfDate` without a
   ≥~120d lag — measured inflation up to +20.7 score points at FY
   boundaries.
3. US backtests keyed on period `end` — measured mean|Δ| 0.7, max 7.4,
   plus restatement leakage (companyfacts has no as-first-filed
   vintages).
4. Trend metrics on unadjusted closes (dossier fields only).

## 6. Recommended follow-ups (cards — no scorer changes in this audit)

- **US `--asof` completeness**: fetch bars ending at `asof` (and
  extend BAR_START back far enough), gate or PIT-flag the Yahoo
  secondary fill, or mark `--asof` output "fundamentals-PIT only —
  price/ownership are current". Small change, real correctness gate
  before anyone backtests the US book.
- **TH PIT constants**: if a TH score-history backtest is ever built,
  use ≥120d (150d convention already in vi-backtest) — document that
  45–60d is the *quarterly* SET deadline, not annual.
- **As-filed vintages (optional, US)**: SEC Financial Statement Data
  Sets for strict first-reported values if restatement leakage ever
  matters (currently documented-only).
- **Adjusted closes for trend fields**: switch `trend_metrics` bars to
  adjclose if VI/ADX/SMA are ever promoted into scoring.

## Reproduction

Harness (not committed — audit scratch): loads the three scorer modules
via importlib, monkeypatches `vi_us_edgar._filed_ok` for the naive arm,
filters Yahoo timeseries by asOfDate+lag for TH arms, scores through the
unmodified `vi.score()`/`vi.intrinsic_value()`. Facts/bars caches live
under `data/` (gitignored). EDGAR verification used
`data.sec.gov/submissions/CIK*.json` accession → filingDate/
acceptanceDateTime/reportDate matching.
