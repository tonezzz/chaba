# VI-US extension — design + pilot scoring (2026-12-14)

Card: `vi-us-extension-design-pilot-scoring-for-761d8c` (follow-on to
OPS-2275 VI-US expansion research). Advisory only — **no changes to the
live `vi-score.py` gate/selection and no US names enter the paper book**;
promotion is a separate decision.

Pilot artifact: `scripts/vi-us-edgar-pilot.py` — scores hand-picked US
names through the **unmodified** `vi-score.py` `score()` /
`intrinsic_value()` (imported), but sources fundamentals from SEC EDGAR
`companyfacts` instead of Yahoo. Raw output:
`data/vi-us-pilot/vi-us-edgar-pilot-v{1,2}-2026-12-14.json` (gitignored
cache dir).

---

## 1. Design — what changes vs the Thai pipeline

### 1.1 Fundamentals source: EDGAR `companyfacts` vs Yahoo timeseries

| | Yahoo (current TH+US path) | SEC EDGAR companyfacts |
|---|---|---|
| Cost | free, no key | free, no key; fair-access ~10 req/s, needs descriptive UA |
| Coverage | `.BK` + US, but BS/CF history modules gutted; timeseries endpoint caps ~5 points/series | all US filers, ~10y annual + quarterly, ~400 us-gaap tags |
| PIT safety | snapshots only accumulate if an archive job runs | each fact carries `filed` → true as-of filtering possible; **caveat:** companyfacts keeps latest-restated values per (start,end) — for strict PIT keep every filed vintage or use SEC Financial Statement Data Sets (quarterly bulk zips, as-filed) |
| Auth | crumb + cookie dance; urllib 429s, full Chrome UA 429s (dispatch lessons) | plain HTTPS GET, stable |
| Structure | normalized field names | XBRL tag heterogeneity — filers migrate tags, tag quarterly rates on FY facts, some tag nothing (see pilot findings) |

**Verdict:** EDGAR is the better US fundamentals source — PIT-capable,
no auth fragility, deeper history. Yahoo stays for prices/trend
(`candle-backtest.fetch_bars` already covers US) and optionally for
fields EDGAR lacks (insider %, sector labels, TTM valuation).

### 1.2 Currency handling

All scorecard inputs are ratios or per-share values — **unitless, so
USD scoring needs no FX conversion**. `REQ_YIELD` already has a US leg
(7% vs TH 9%). Recommendations:

- Score in USD terms; report currency per name.
- USD/THB FX risk is a *portfolio* concern, not a per-name score input —
  do not haircut scores; if the US leg ever goes live, size it as a
  separate currency sleeve.
- Per-share values (DPS, EPS, OE/share) are USD — fine since price is
  USD too; ratios cancel.

### 1.3 Liquidity universe (US)

Thai side ranks SET by median daily turnover value from the siamchart
EOD zip. US equivalent proposal:

1. Constituent list: S&P 500 + Nasdaq-100 tickers (free; e.g. Wikipedia
   `/wiki/List_of_S%26P_500_companies` — ~600 names, single fetch).
2. Liquidity filter: median daily ** dollar volume** over ~3 months >
   ~$25–50M, computed from `fetch_bars` volume×close (already cached
   per symbol; ~600 symbols ≈ 10–20 min first run).
3. Optional sector balance via the existing `sector_cap` variant
   mechanism (Yahoo `quoteType` sector — see 1.4).

This yields ~300–450 liquid US large caps — comparable depth to the
TH liquid universe.

### 1.4 Sector map: GICS vs SET/labels

- SET names carry no formal sector taxonomy in the pipeline; run-2 and
  `vi-assess.py` already display **Yahoo sector/industry labels**
  ("Technology", "Consumer Defensive", …) and `vi-sector-decay` keys
  off them.
- EDGAR has **no sector field**. Options: (a) keep Yahoo `quoteType`
  sector for US names — zero new dependency, consistent with existing
  reports; (b) GICS via a paid/derived source — not worth it now.
- **Recommendation:** Yahoo sector labels for US (same surface as TH);
  revisit GICS only if a sector-neutrality rule needs finer buckets.

### 1.5 Dividend / owner-alignment field equivalents

| Scorecard input | TH (Yahoo) | US (EDGAR) | Gap? |
|---|---|---|---|
| `held_insiders` | `heldPercentInsiders` | **none** — insider holdings live in DEF 14A (heavy XML parse) or paid feeds | **flag** — scorer defaults to neutral 0.3; US large caps cluster ~1–15% so the term is low-information anyway |
| `held_institutions` | `heldPercentInstitutions` | none (13F data is quarterly, per-manager) | same neutral treatment |
| `dividend_yield` / `div5y_avg_yield` / `dividend_rate` | Yahoo dividend fields | **derive**: `PaymentsOfDividends(CommonStock)` ÷ wavg shares → DPS → ÷ price. Do NOT use `*DividendsPerShare*` tags — verified misused (quarterly rate tagged on FY facts, V FY2026=0.67 vs true ~$2.7) | derivation needed; works |
| auditor churn | none (neutral 0.5 partial) | same | unchanged |

### 1.6 Subscore → US data-source map

| Subscore (weight) | Inputs | US source | Clean equivalent? |
|---|---|---|---|
| profitability (20) | ROE, ROIC≈NOPAT/(eq+debt−cash), op-margin CV | EDGAR: NetIncomeLoss, StockholdersEquity(∗NCI variant), OperatingIncomeLoss (pretax fallback), GrossProfit/CostOfRevenue | **yes** for operating cos; banks: ROE ok, "ROIC"/margins meaningless; REITs: book ROE understates (FFO-based) |
| earnings consistency (15) | NI>0 frac over 5y, swing (v2) | EDGAR NI annual series (~10y depth — *better* than Yahoo's ~5) | **yes** |
| balance sheet (20) | net debt/EBITDA, interest coverage, FCF+ yrs | EDGAR debt/cash/EBITDA approximations | **partial** — net debt is meaningless for banks (deposits fund assets); FCF undefined for banks (no capex tag) and distorted for REITs (capex=property acquisitions) and partially utilities (rate-base capex untagged, e.g. NEE) |
| moat proxies (15) | margin CVs, capex/rev, R&D/rev | EDGAR | **yes** for operating cos; banks/REITs degrade to defaults |
| owner alignment (10) | insider %, dividend consistency | dividends: derived (above); insiders: **no clean free source** | **partial** — insider term stuck at neutral 0.3 unless DEF 14A parse or paid feed added |
| valuation/MOS (20) | FCF yield, earnings yield, P/E, P/B → IV | EDGAR + price | **partial** — FCF yield broken for banks/REITs; latest-FY P/E approximates TTM P/E (no TTM chain built); req yield US=7% already coded |

**Subscores with no clean equivalent (must flag in any build):**
insider ownership %, bank/financial-statement semantics (net debt,
EBITDA, FCF, interest coverage all mis-specified for Financials),
REIT FFO vs FCF, utility capex tagging gaps.

### 1.7 Other findings from the pilot that shape the build

- **CIK mapping can point at the wrong entity.** `company_tickers.json`
  maps XOM → CIK 2115436 "ExxonMobil Holdings Corp" (post-2025 holdco
  that files only Form 4s); the operating financials live at CIK 34088.
  Build must verify the mapped CIK actually files 10-K/10-Q
  (`submissions` API `filings.recent`) and fall back to former/
  co-registrant entities.
- **Instant facts need an `fp=='FY'` filter** — companyfacts mixes
  quarterly balance-sheet dates; unfiltered picks stale/parent-only
  equity (V's `StockholdersEquity` stops at 2011).
- **Tag migration is real** — prefer the candidate tag whose series
  reaches the most recent FY (V moved to
  `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`).
- **Share counts have a fallback chain**: wavg diluted → wavg basic →
  dei cover count (only if fresh vs latest FY — V's is stale 2010) →
  NI÷EPS implied → manual/secondary. V needed a manual override this
  pilot; a production build wants a secondary shares source (e.g.
  Yahoo `quoteSummary.sharesOutstanding` — one crumb-auth call per
  name, or Nasdaq/stockanalysis scrape) for the residual gaps.
- **run-2 vs master scorer divergence**: the committed run-2 scorecard
  (84 US names, 5 gate-pass) came from a dispatch-variant scorer with
  different subscore formulas and an 8% flat req yield; master
  `vi-score.py` v1 uses US=7%. A US build must first decide which scorer
  is canonical (recommend: master v1/v2 as the paper-track truth, treat
  run-2 as exploratory).

---

## 2. Pilot — 12 US names, EDGAR fundamentals, master scorer v1

Scorer: `vi-score.py` `score(m,"US","v1")` + `intrinsic_value` unchanged.
Prices: Yahoo chart close 2026-12-11 (last bar). All values USD.
Gate = score≥60 AND price ≤ 0.77×IV. **0/12 gated.**

| Sym | Sector | Score | Px | IV | P/IV | PE(FY) | P/B | Div yld | ROE | ND/EBITDA | Run-2 score* | Sanity |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CAT | Industrials | 71.3 | 530 | 303 | 1.75 | 28.2 | 11.7 | 1.1% | 41.7% | 2.0 | 73.8 | ROE high (buyback-shrunk equity) but directionally right; expensive → correctly fails MOS |
| JNJ | Health Care | 70.7 | 258 | 113 | 2.28 | 23.4 | 7.7 | 2.0% | 32.9% | 0.8 | 76.4 | metrics plausible; priced far above IV |
| V | Financials | 69.7 | 429 | 165 | 2.60 | 32.9 | 21.4 | 0.7% | 65.1% | 0.4 | 77.7 | ROE ~65% real for Visa; share count manual (see gaps); correctly fails MOS |
| WMT | Cons. Staples | 67.9 | 124 | 25 | 4.90 | 45.5 | 10.0 | 0.8% | 22.0% | 0.9 | 71.6 | WMT is genuinely expensive — IV≈$25 vs $124 is the honest VI answer |
| MSFT | Info Tech | 67.1 | 440 | 136 | 3.24 | 24.5 | 7.4 | 0.8% | 30.2% | 0.2 | 74.7 | clean data; growth name fails value gate as expected |
| XOM | Energy | 67.0 | 153 | 97 | 1.57 | 22.8 | 2.5 | 2.6% | 11.1% | 0.3 | 73.9 | cyclical; v2 mid-cycle IV=97 unchanged; borderline quality |
| KO | Cons. Staples | 66.1 | 94 | 22 | 4.31 | 31.0 | 12.6 | 2.2% | 40.7% | 2.0 | 74.2 | ROE ~40% real (equity shrunk); expensive → fails MOS correctly |
| HON | Industrials | 59.9 | 228 | 113 | 2.02 | 31.0 | 10.5 | 2.0% | 34.0% | 9.5 | 83.4 | just under gate; ND/EBITDA inflated by spin-off debt paydown timing |
| PLD | Real Estate | 46.7 | 125 | 35 | 3.61 | 36.0 | 2.3 | 3.1% | 6.3% | 4.9 | — | REIT: FCF/ROE/book metrics mis-specified — needs FFO variant, not this scorer |
| JPM | Financials | 45.8 | 303 | 283 | 1.07 | 14.8 | 2.3 | 2.0% | 15.7% | 3.8 | 62.5 | bank: ND/EBITDA & FCF legs meaningless (no capex tag); IV from NI only; balance_sheet≈0.13 drags score |
| BAC | Financials | 45.1 | 45 | 52 | 0.87 | 11.4 | 1.2 | 2.8% | 10.1% | 8.4 | 63.0 | same bank caveat; P/IV<1 looks attractive but driven by NI-IV on a cyclical-earnings bank |
| NEE | Utilities | 39.1 | 80 | 49 | 1.65 | 24.2 | 3.0 | 2.8% | 12.5% | 6.1 | 59.3 | capex untagged in EDGAR → FCF legs default-low; regulated utility isn't a VI candidate anyway |

\* run-2 = `docs/reports/2026-12-12-vi-score-phase0-run2.json` (different
scorer variant + 8% req yield) — included for directional comparison
only; scores are NOT comparable point-for-point.

**Machine-vs-known-fundamentals sanity:** ROE, P/E, P/B, dividend yield
all land within reasonable distance of street figures for every name.
The two systematic divergences are exactly the flagged ones: banks
score low on balance-sheet/FCF legs they can't meaningfully report,
and REITs score low on book metrics that don't apply. V's GATE flip
between runs (80.9 → 69.7) demonstrates why the share-count fallback
chain matters — the first run used a stale 2009 dei count.

v2 scorer (mid-cycle/cyclical variant) scores are 6–14 pts lower across
the board (CAT 60.3, MSFT 59.3) — same direction as the TH experience;
which scorer is canonical for US is an open decision for the build card.

---

## 3. Go / no-go

**GO — worth a build card**, scoped as follows:

1. `vi-edgar.py` fundamentals adapter: companyfacts fetch+cache,
   concept-fallback extraction (the pilot's `CONCEPTS` map is ~80%
   of the work), CIK-resolution guard (verify 10-K filing entity),
   fp=='FY' instant filter, filed-date PIT option.
2. US universe builder: index constituents + dollar-volume filter via
   existing `fetch_bars`.
3. Sector-aware overrides: Financials → NI-based IV, neutral
   balance-sheet/moat legs (or dedicated bank subscore); REITs →
   FFO-based variant or exclusion; Utilities → accept degraded FCF leg.
4. Shares-source fallback for tag-gap filers (Yahoo quoteSummary
   sharesOutstanding/insider% as secondary fill would also close the
   owner-alignment gap in one stroke).
5. Validation pass vs run-2/Yahoo overlap (~85 names) before any gate
   semantics are touched.

**Cost estimate:** ~3–4 dispatch-sized units — adapter+tests ~1.5,
universe+liquidity ~0.5, sector overrides ~1, validation/calibration
~0.5–1. Ongoing cost ≈ zero (free data, polite pacing; ~600 names ×
~1s ≈ 10 min per refresh, cacheable monthly/quarterly since fundamentals
move slowly).

**Key risks:** XBRL tag heterogeneity (mitigated by fallback chains +
missing-data flags, not eliminated); scorer-canonical decision pending;
insider-ownership gap caps owner_alignment at ~neutral for all US names
(uniform, so it doesn't distort ranking much); US large-cap valuations
are efficient — expect the MOS gate to pass rarely (0/12 here, consistent
with run-2's 5/84) — the US leg's value is diversification and data
quality, not a higher hit rate.

**Recommendation: file the build card.** US extension is feasible with
free PIT-safe data; the pilot proves the score math ports cleanly and
identifies exactly which legs need sector-aware treatment.
