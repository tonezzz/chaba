# Dispatch outcome — vi-quant-hybrid-stock-framework-phase-0-77135e

## What was done

Phase 0 of the VI-quant hybrid framework (ThaiVI-style business scoring ×
quant timing): built `scripts/vi-score.py` and produced the first scored
candidate report over a 148-name universe (63 liquid SET `.BK` + 85
S&P500/N100 US names).

## Key data findings (all verified live 2026-12-12)

- **Alpha Vantage is a dead end for this project** — no `.BK` coverage,
  25 req/day shared free quota, fundamentals premium-gated. Not used.
- **Yahoo `quoteSummary` BS/CF history modules are skeleton-gated** —
  `balanceSheetHistory`/`cashflowStatementHistory` return only
  `endDate` (+`netIncome` for CF), even for AAPL.
- **NEW free data path found: `fundamentals-timeseries` endpoint**
  (`query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/
  timeseries/{sym}?type=...&merge=false`) — returns point-in-time
  quarterly AND annual time series for ~25 fundamental fields
  (assets, debt, equity, cash, interest, NI, op income, gross profit,
  cost of revenue, FCF, OCF, capex, D&A, working capital, netPPE,
  goodwill, minority interest, opex) **including `.BK` tickers**
  (verified PTT/DELTA/CPALL). No crumb needed. ~5 points per series
  (API cap) — but that IS the point-in-time history Layer-4 backtesting
  needs; an archive job can accumulate snapshots.
- Not exposed: `annualTotalRevenue`, EPS types, dividend-per-share.
  Revenue comes from `incomeStatementHistory` (4 fiscal years).
- `quoteSummary` needs crumb + A3 cookie: A3 comes from fc.yahoo.com
  (404s but still Set-Cookies); crumb from `/v1/test/getcrumb`.
- Dividends via chart API `events=div` — works for `.BK` and US.

## Yahoo access gotchas (cost ~40 min of dispatch)

- `urllib` gets HTTP 429 on query2 even with valid crumb+cookie;
  `curl` (HTTP/2) passes → script shells out to curl.
- A **full Chrome UA string gets 429** while plain `Mozilla/5.0` passes
  — reproducible. Script uses `Mozilla/5.0`.
- `curl --fail` suppresses cookie-jar writes on the fc.yahoo.com 404
  that hands out A3 — do not use it there.
- getcrumb is the most rate-limited endpoint; script persists crumb
  (<12h) and auto re-warms on crumb errors.

## Results

`reports/vi-score-20261212.{md,json}` — 141/148 scored (7 symbols
unsupported by Yahoo: INTUCH.BK, AIS.BK, DTAC.BK, BTU.BK, MAKRO.BK,
BE.BK, CE.BK — delisted/coverage gap, documented). **20 gate-pass
candidates**: TOA.BK, PYPL, INTU, CRM, AMATA.BK, CPN.BK, CMCSA,
SYNTEC.BK, PTT.BK, GLOBAL.BK, MINT.BK, QH.BK, T, TOP.BK, CK.BK,
BBL.BK, GPSC.BK, CRC.BK, FPT.BK, BJC.BK. Recognizable quality names
surface (INTU/CRM/PYPL/CMCSA; Thai: TOA/PTT/CPN/AMATA); high scorers
failing only the MOS gate include ACN, COM7, QCOM, PTTEP, ADVANC,
HMPRO, NVDA, NFLX, PG.

Sanity flags a VI reviewer should note: TOP.BK P/E 2.4, QH.BK
ND/EBITDA 12.9x, FPT.BK 21.8x pass the heuristic gate — exactly the
kind of names the human scuttlebutt layer exists to veto. FCF-based IV
is replaced by net income for Financial Services (banks' FCF is
meaningless — caught KBANK producing a nonsense IV=1111 before fix).

## Files

- `scripts/vi-score.py` — stdlib + curl; `--sample/--tickers/--limit/
  --refresh/--json/--md`; per-symbol cache in `data/vi-score/` (gitignored)
- `reports/vi-score-20261212.md` / `.json` — the scored report (committed
  via `git add -f`, reports/* is gitignored by default)
- `docs/ssot/jobs/trading/2026-12-12-vi-quant-phase0-data-path.yml` —
  durable trail: data path, scoring notes, Layer-4 point-in-time note,
  open gaps

## How to verify

```
python3 scripts/vi-score.py --sample   # 16-name smoke (~1 min, cached)
python3 scripts/vi-score.py            # full 148 (~25 min first run)
```

## Lessons

- Yahoo quoteSummary BS/CF history is skeleton-gated; use the
  fundamentals-timeseries endpoint instead — it also covers .BK.
- query2.finance.yahoo.com 429s urllib clients AND full Chrome UA
  strings; plain `Mozilla/5.0` + curl passes.
- `curl --fail` on fc.yahoo.com loses the A3 cookie — the 404 IS the
  cookie handout.
- FCF/share ÷ 8% IV breaks for banks — swap in net income for
  Financial Services before trusting MOS flags.
