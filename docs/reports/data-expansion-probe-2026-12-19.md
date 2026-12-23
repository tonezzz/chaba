# Data expansion probe — Thai-market targets — 2026-12-19

**Card:** `lab-data-expansion-probe` (OPS-2670; sibling shape to
`lab-set-margin-credit-probe` / OPS-0138 — recon matrix first, build
only confirmed-available data).
**Timebox:** recon ~1.5h + build; all probes live-verified 2026-12-19.
**Scripts:**
- `experiments/gold-thb-usd-causality/live/fetch_set_market_stats.py` — mktstat xls → `set_market_stats_monthly.csv`
- `experiments/gold-thb-usd-causality/live/fetch_bot_macro.py` — BTWS rid223 + TPSO CPI → `bot_interest_rates_monthly.csv`, `th_cpi_monthly.csv`
- `experiments/gold-thb-usd-causality/live/derive_set_breadth.py` — set_pit_stocks panels → `set_breadth_daily.csv`
- `experiments/gold-thb-usd-causality/live/fetch_set_market_live.py` — playwright harvest of `/api/set/*` → 11 `set_*` CSVs
- Trail: `docs/ssot/jobs/lab/2026-12-19-data-expansion-probe.yml`
- Job: `set-market-expansion` (tony_dell, daily 07:20) in `ssot.jobs.yml`

## Verdict

**7 targets → 4 already existed, 3 built, 1 auth-gated negative.**
15 new/confirmed datasets collected and verified; the recurring job
`set-market-expansion` accrues the snapshot-only series forward.

| # | Target | Status | What exists now |
|---|---|---|---|
| 1 | MAI index daily | **already existed** | `data/mai.csv` — 5,914 rows, 2002-09-03→2026-12-18, siamchart zips via `fetch_funds.py`. No build needed. |
| 2 | Market breadth | **built (2 layers)** | (a) `set_breadth_daily.csv` — derived advancers/decliners/unchanged, up/down volume, 252d new-highs/lows over the 291 `set_pit_stocks` panels, 10,512 trading days back to 1984 (thin early — only oldest listings). (b) `set_market_info_daily.csv` — OFFICIAL gainer/loser/unchanged security counts + volumes per market, forward-accrual only. |
| 3 | SET turnover/value | **built** | `set_market_stats_monthly.csv` — monthly+yearly market stats (turnover value M.Baht, market cap, PE, PBV, DY, TRI index) for SET+mai, 1,356 rows. `set.csv` already has daily share VOLUME; daily market VALUE now accrues via `set_market_stats_five_day.csv`. |
| 4 | BOT macro | **built (rates+CPI); GDP negative** | `bot_interest_rates_monthly.csv` — BTWS_STAT rid=223 full rate complex (Policy Rate/MPR, money-market, BIBOR, THOR, deposit/lending), 46,436 rows, 2005-01→2025-07 (~60 series; table lags ~4 months). `th_cpi_monthly.csv` — TPSO OpenAPI headline CPI, 287 months 2003-01→2026-11. **GDP: not collected** — NESDC Akamai JS-challenge, World Bank API WAF-blocks fleet egress, api.imf.org returns 204 (key required). |
| 5 | DXY + DFII10 | **already existed** | `dxy.csv` (4,031 rows, Yahoo DX-Y.NYB), `real10y.csv`, `fred_DFII10.csv`, `dfii5.csv`, `breakeven10y.csv`, `us10y.csv` — all maintained by `collect.py`. No build needed. |
| 6 | WGC CB gold | **NEGATIVE — auth-gated** | gold.org xlsx downloads ("World official gold holdings", "Changes") return "Sign in to download this file" — free WGC account required. Underlying IMF IFS: legacy `dataservices.imf.org` dead, `api.imf.org` SDMX → 204 (API key now required), World Bank API WAF-blocked. **Needs Tony's call:** free WGC login creds, paid IMF, or skip. |
| 7 | Bonus: short-sale / NVDR | **built (forward accrual)** | Short sales: `fromDate/toDate` params work but window ≤ ~6 months ending today → `set_short_sales_daily.csv` (238 symbols/day: volume/value/short-position local+NVDR+total). NVDR: `set_nvdr_{overview,comparative,method,sector,stock}_daily.csv` + `set_nvdr_outstanding.csv` — per-symbol NVDR buy/sell/net/underlying + outstanding shares; stock-trading & outstanding-share accept `?date=DD/MM/YYYY` but reject > ~1 month. |

## Availability matrix (detail)

### set.or.th `/api/set/*` — all Incapsula-walled (403 to curl)

Every endpoint verified live via playwright `page.evaluate(fetch)`
after warming `www.set.or.th` origin on tony-dell (pattern:
`fetch_set_investor_type.py`). Param behavior probed 2026-12-19:

| Endpoint | Granularity | History depth | Params | Verdict |
|---|---|---|---|---|
| `market/five-day` | 5 records | trailing 5d; last record may be a **non-midnight as-of quote** duplicating last close under a non-trading date — collector filters `T00:00:00` records | none honored (`?period`, `?date` ignored) | forward accrual → index levels (11 syms) + 6 market stats × SET/mai |
| `market/{SET,mai}/info` | daily snapshot | current session only (`?date=` ignored) | none | official breadth-adjacent: transaction count, gainer/unchanged/loser **counts + volumes** |
| `index/{SET,SET50,SET100,mai}/performance` | daily snapshot | current session | none | marketCap, PE, PBV, DY, EPS, YTD turnover, 1/3/6m/YTD returns |
| `index/{i}/latest-historical-trading` | single day OHLCV | current only | none | skipped — duplicates set.csv/mai.csv |
| `nvdr-trade/overview` `comparative-data` `trading-by-method` | daily snapshot | current only | none | NVDR totals per market + method split |
| `nvdr-trade/trading-by-sector?market=` | daily snapshot | current only | `market=SET|mai` | per-sector NVDR trading |
| `nvdr-trade/stock-trading` | daily per-symbol | **~1 month** via `?date=DD/MM/YYYY`; `sortBy=symbol` required (others 404 "Invalid Sort") | date,sortBy,sectors,symbols | per-symbol NVDR buy/sell/net vol+value+underlying |
| `nvdr-trade/outstanding-share` | snapshot per-symbol | **~1 month** via `?date=`; older → "Date not allowed" | date,symbols,sectors,type | NVDR investment vs paid-up capital |
| `shortsales/statistics/list` | per-symbol aggregate | **≤ ~6 months**, must end ≤ today; per-day via `fromDate==toDate` (DD/MM/YYYY); 7mo → "Invalid selected period" | fromDate,toDate,symbols | short-sale volume/value + positions, local+NVDR+total |
| `market/{m}/investor-type-chart?period=` | trailing ~5d daily + 13 monthly | no daily history | period=5D/1Y only | **already collected** by `fetch_set_investor_type.py` (fdi-sector-impact) — not duplicated |

### BOT / TPSO

| Source | Result |
|---|---|
| `app.bot.or.th/BTWS_STAT ... reportID=223` | FM_RT_001_S2 interest rates, monthly 2005-01→2025-07 published; range-post works (same mechanism as `bot_credit_harvest.py`); **table lags ~4 months** — fresher MPR record is the MPC scrape behind `fdi-sector-impact/data/bot_policy_rate.xlsx` |
| `apigw.bot.or.th` | dead — connection fails |
| `index-api.tpso.go.th/OpenApi/Cpig/Month` | keyless JSON POST; type=TG commodity=00000 yearBase=2566; verified back to BE 2519 (1976); collector floors at BE 2546 (2003) |
| NESDC GDP | Akamai JS-challenge — not probed further (timebox) |
| World Bank API | WAF 5xx block on fleet egress (recon) |
| api.imf.org SDMX | HTTP 204 — API key now required |

### WGC / IMF CB gold

| Source | Result |
|---|---|
| `gold.org/goldhub/data/gold-reserves-by-country` page | public page lists 4 xlsx (holdings, changes, CBGA sales, quarterly FX) |
| `gold.org/download/file/*.xlsx` | **403 "Sign in to download this file"** — free account wall |
| IMF IFS (underlying) | legacy REST dead; new SDMX needs key |

## Datasets produced (verified coverage)

| CSV (`experiments/gold-thb-usd-causality/data/`) | Rows | Coverage | Producer |
|---|---|---|---|
| `set_market_stats_monthly.csv` | 1,356 | monthly+yearly, SET+mai | `fetch_set_market_stats.py` (weblink xls, no auth) |
| `bot_interest_rates_monthly.csv` | 46,436 | 2005-01→2025-07, ~60 rate series | `fetch_bot_macro.py` (BTWS rid223) |
| `th_cpi_monthly.csv` | 287 | 2003-01→2026-11 monthly CPI | `fetch_bot_macro.py` (TPSO API) |
| `set_breadth_daily.csv` | 10,512 | 1984→2026-12-18 (291 panels; thin pre-2012) | `derive_set_breadth.py` |
| `set_index_levels_five_day.csv` | 44 | 4 trading days × 11 index symbols | `fetch_set_market_live.py` |
| `set_market_stats_five_day.csv` | 48 | 4d × 6 stats × SET/mai | same |
| `set_market_info_daily.csv` | 2 | 2026-12-18 SET+mai | same |
| `set_index_performance_daily.csv` | 4 | 2026-12-18 × 4 indices | same |
| `set_nvdr_overview_daily.csv` | 2 | SET+mai | same |
| `set_nvdr_comparative_daily.csv` | 1 | market-wide | same |
| `set_nvdr_method_daily.csv` | 8 | SET+mai × 4 methods | same |
| `set_nvdr_sector_daily.csv` | 36 | 28 SET + 8 mai sectors | same |
| `set_nvdr_stock_daily.csv` | 479 | per-symbol NVDR trading | same |
| `set_nvdr_outstanding.csv` | 946 | per-symbol NVDR outstanding | same |
| `set_short_sales_daily.csv` | 238 | per-symbol short sales | same |

First live run verified on tony-dell 2026-12-19 (all 11 API CSVs,
sane values: SET PE 13.4 / PBV 1.32 / DY 4.43; NVDR SET 404 cos,
~1.2B sh/day; shortsales positions populated).

## Caveats / honest negatives

- **Breadth universe ≠ full SET.** `set_pit_stocks` = 291 lab panels
  (the point-in-time investable universe), not the ~870-name register.
  Early years (pre-2012) have n<50 names/day — treat as lab-universe
  breadth. Official counts now accrue daily via `set_market_info_daily.csv`.
- **All `/api/set/*` series are snapshot/trailing** — daily history
  accrues forward only; backfills bounded by API windows
  (shortsales ~6mo via `--backfill-short N`, nvdr ~1mo via
  `--backfill-nvdr`).
- **BTWS rid223 lags ~4 months** (title "Jan.2005-Jul.2025", updated
  Aug-2025) — it is the monthly history backbone, not the freshest
  policy-rate tick (that's the MPC scrape in fdi-sector-impact).
- **TPSO CPI is rebased** to yearBase 2566 — index comparable within
  series; `change_yoy` is the cleaner cross-time signal.
- **GDP remains uncollected** — all probed doors gated (Akamai/WAF/key).
  FRED has Thai GDP? (not probed — FRED key exists in gold-lab env;
  possible cheap follow-up: `NY.GDP.MKTP.KD.ZG` THA via fredgraph.csv
  pattern already used for DFII10.)
- **WGC CB gold blocked on credentials** — decision needed (see card).

## Job registration

`set-market-expansion` — tony_dell, daily 07:20, 20m timeout,
4-step `|| true` chain (mktstat xls → BOT macro → breadth → playwright
live API). Manifests regenerated: `systemd/generated/tony_dell/
set-market-expansion.{service,timer}` + `docs/ssot/generated/
jobs.tony_dell.yml`. Install path: jobs-units-converge post-merge
(auto-installs committed manifests) — card notes this.

## Follow-ups worth carding

1. **WGC/CB gold**: needs free gold.org login creds (or IMF key) —
   Tony decision.
2. **Thai GDP**: cheap try via FRED `NY.GDP.MKTP.KD.ZG`/level series
   for THA (fredgraph.csv pattern, key already in gold-lab env).
3. **Shortsales/nvdr backfill**: run `--backfill-short ~120` and
   `--backfill-nvdr` once post-merge to fill the API windows.
4. **MAI five-day index**: `market/five-day` already carries `mai`
   index levels daily — now accruing in `set_index_levels_five_day.csv`.
