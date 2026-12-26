# Dispatch outcome — lab-data-expansion-probe (OPS-2670)

**Branch:** `dispatch/20261219-153732-tony-approved-chat-2026-12-19-`
**Commit:** `f9a461bd458` — 12 files, +1692/−116

## What changed / was found

Phase-1 recon matrix for all 7 targets (full detail in
`docs/reports/data-expansion-probe-2026-12-19.md`):

- **Already existed (no build):** MAI index daily (`data/mai.csv`,
  5,914 rows via siamchart in `fetch_funds.py`); DXY + DFII10/real-yield
  suite (`dxy.csv`, `real10y.csv`, `fred_DFII10.csv`, etc. via
  `collect.py`).
- **Built + verified:**
  - `fetch_set_market_stats.py` → `set_market_stats_monthly.csv`
    (1,356 rows; monthly+yearly SET/mai turnover value, market cap,
    PE/PBV/DY, TRI — via no-auth weblink.set.or.th xls).
  - `fetch_bot_macro.py` → `bot_interest_rates_monthly.csv`
    (46,436 rows, 2005-01→2025-07, ~60 rate series incl Policy Rate,
    BTWS rid223 range-post) + `th_cpi_monthly.csv` (287 months,
    2003-01→2026-11, TPSO keyless OpenAPI).
  - `derive_set_breadth.py` → `set_breadth_daily.csv` (10,512 days,
    advancers/decliners/unchanged, up/down volume, 252d NH/NL over
    291 set_pit_stocks panels; excludes SET/SET50/SET100/MAI
    index pseudo-panels).
  - `fetch_set_market_live.py` → 11 CSVs from the Incapsula-walled
    `/api/set/*` surface via playwright (verified end-to-end on
    tony-dell): five-day index levels + market stats, market info
    (official gainer/loser counts+volumes), index performance,
    NVDR overview/comparative/method/sector/stock/outstanding,
    short sales.
- **Negative (documented):** WGC CB gold xlsx is login-gated
  ("Sign in to download this file"); IMF IFS legacy API dead, new
  api.imf.org needs key; World Bank WAF-blocked; Thai GDP gated on
  all probed doors (NESDC Akamai, WB WAF, IMF key).
- **Bonus answers:** shortsales history = ~6-month sliding window
  (params work, per-day via fromDate==toDate); NVDR stock-trading +
  outstanding-share ~1-month `?date=` window; investor-type-chart
  already collected — not duplicated.

## Job / infra

- New job `set-market-expansion` in `docs/ssot/infrastructure/
  ssot.jobs.yml` (tony_dell, daily 07:20, 20m): 4-step `|| true`
  chain — mktstat xls → BOT macro → breadth → xvfb playwright live
  API. Regenerated `systemd/generated/tony_dell/set-market-expansion.
  {service,timer}` + `docs/ssot/generated/jobs.tony_dell.yml`.
  Install lands via jobs-units-converge post-merge (declared, not
  installed — per dispatch rails no deploy).
- `scripts/data-asset-catalog.py` gold-lab-data seed updated
  (schema hint + match list); `docs/ssot/generated/data-assets.yml`
  regenerated — `set-market-expansion` now listed as producer of
  gold-lab-data.
- Trail: `docs/ssot/jobs/lab/2026-12-19-data-expansion-probe.yml`.

## How to verify

- Report matrix: `docs/reports/data-expansion-probe-2026-12-19.md`.
- Collector smoke tests already run: rates (46,436 rows), CPI
  (287), mktstat (1,356), breadth (10,512) on con01; live API
  (11 CSVs) on tony-dell `/tmp/setlive` harness — outputs copied
  into worktree `experiments/gold-thb-usd-causality/data/` (gitignored).
- Post-merge: confirm `set-market-expansion.timer` active on
  tony-dell after jobs-units-converge; first run ~07:20 next day.

## Open decisions for Tony (in report)

1. WGC/CB gold: provide free gold.org login creds, get IMF key, or
   skip — currently uncollected.
2. Thai GDP: cheap next try = FRED THA series (fredgraph.csv pattern,
   key already in gold-lab env).
3. Optional one-time backfills post-install: `--backfill-short ~120`
   and `--backfill-nvdr` on fetch_set_market_live.py.

lessons:
- set.or.th /api/set/market/five-day appends a NON-midnight as-of
  quote record (e.g. '2026-12-19T03:20:11+07:00' on Saturday) that
  duplicates the last close under a non-trading date — filter
  records to 'T00:00:00' timestamps before treating max(date) as the
  trading day, or NVDR/shortsale date-param calls hit non-trading
  days and return empty.
- set.or.th shortsales/statistics/list takes fromDate/toDate in
  DD/MM/YYYY but rejects windows >~6mo or ending in the future;
  nvdr-trade stock-trading/outstanding-share take ?date=DD/MM/YYYY
  but reject >~1mo — all snapshot endpoints are forward-accrual
  only, budget backfills inside those windows.
- BTWS_STAT range-post silently falls back to the default ~6-period
  view when the To selector exceeds the table's real last period —
  probe the default view first to learn the published frontier
  (bot_credit_harvest.py already encodes this).
- set_pit_stocks/ contains index pseudo-panels (SET, SET50, SET100,
  MAI) alongside stock CSVs — exclude them or "breadth" counts the
  index as a 1975-listed stock and explodes the date range.
- gold.org data downloads are login-gated even though the hub page
  is public — check the download endpoint early; "public page +
  gated file" is a distinct availability class worth recording.
