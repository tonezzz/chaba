# VI-Quant Hybrid — Phase 0 scorecard (2026-12-12)

Universe: 80 liquid SET names (siamchart turnover rank) + 70 US large caps. Scored 149; **6 pass the gate** (score≥60 AND price ≤ 77% of intrinsic value).

Data: Yahoo quoteSummary + fundamentals-timeseries (crumb auth) for annual fundamentals; Yahoo chart API for prices/trend. Thai cash-flow statement module is gutted upstream — FCF comes from the timeseries endpoint. See docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.

## Gated candidates (score + MOS)

| Sym | Region | Score | Price | IV | P/IV | FCF yld | ROE | NetD/EBITDA | Int cov | >200d | VI+/VI- | ADX |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BBL.BK | TH | 61 | 179.00 | 257.77 | 0.69 | 25.0% | 8.0% | — | — | n | 0.93/1.05 | 12 |
| TOP.BK | TH | 69 | 52.25 | 72.93 | 0.72 | 23.2% | 8.5% | 2.5 | 2.8 | n | 0.76/0.91 | 18 |
| RCL.BK | TH | 74 | 38.50 | 84.19 | 0.46 | -6.0% | 15.3% | 0.7 | 9.5 | Y | 0.99/0.85 | 26 |
| SPALI.BK | TH | 60 | 15.10 | 31.53 | 0.48 | -0.4% | 7.5% | 4.6 | 6.2 | n | 0.99/0.96 | 32 |
| SIRI.BK | TH | 62 | 1.43 | 3.33 | 0.43 | 27.8% | 9.1% | 11.4 | 8.5 | n | 1.06/0.87 | 18 |
| AEONTS.BK | TH | 65 | 89.50 | 139.28 | 0.64 | 21.6% | 11.4% | — | — | n | 1.00/0.98 | 17 |

## Top 25 by score (regardless of gate)

| Sym | Region | Score | Gate | Price | IV | P/IV | Components |
|---|---|---|---|---|---|---|---|
| PTTEP.BK | TH | 80 | — | 141.00 | 180.94 | 0.78 | prof=0.60 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=1.00 |
| TFG.BK | TH | 78 | — | 9.80 | 6.10 | 1.61 | prof=0.82 earn=0.70 bala=1.00 moat=0.33 owne=0.95 valu=0.81 |
| RCL.BK | TH | 74 | PASS | 38.50 | 84.19 | 0.46 | prof=0.62 earn=0.94 bala=0.82 moat=0.33 owne=0.95 valu=0.85 |
| AMATA.BK | TH | 74 | — | 24.50 | 24.16 | 1.01 | prof=0.55 earn=0.94 bala=0.74 moat=0.33 owne=0.95 valu=0.99 |
| BTG.BK | TH | 74 | — | 22.25 | 14.98 | 1.49 | prof=0.77 earn=0.70 bala=0.88 moat=0.33 owne=0.72 valu=0.92 |
| THAI.BK | TH | 74 | — | 4.84 | 4.20 | 1.15 | prof=0.82 earn=0.47 bala=0.88 moat=0.33 owne=0.95 valu=0.92 |
| ADVANC.BK | TH | 74 | — | 328.00 | 139.53 | 2.35 | prof=0.82 earn=0.94 bala=0.95 moat=0.33 owne=0.95 valu=0.48 |
| ICHI.BK | TH | 73 | — | 16.65 | 9.53 | 1.75 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.42 |
| HMPRO.BK | TH | 73 | — | 6.40 | 4.68 | 1.37 | prof=0.78 earn=0.94 bala=0.89 moat=0.33 owne=0.95 valu=0.55 |
| OSP.BK | TH | 73 | — | 21.65 | 9.50 | 2.28 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.40 |
| ADBE | US | 73 | — | 207.89 | 221.68 | 0.94 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.28 valu=0.73 |
| PTT.BK | TH | 73 | — | 37.80 | 38.22 | 0.99 | prof=0.37 earn=0.94 bala=0.84 moat=0.33 owne=0.95 valu=1.00 |
| TASCO.BK | TH | 72 | — | 15.50 | 11.40 | 1.36 | prof=0.38 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.79 |
| NKE | US | 70 | — | 34.16 | 38.56 | 0.89 | prof=0.82 earn=0.94 bala=0.82 moat=0.33 owne=0.53 valu=0.65 |
| CPN.BK | TH | 70 | — | 64.75 | 41.78 | 1.55 | prof=0.60 earn=0.94 bala=0.73 moat=0.33 owne=0.95 valu=0.72 |
| SPRC.BK | TH | 69 | — | 12.15 | 3.05 | 3.98 | prof=0.31 earn=0.70 bala=0.91 moat=0.33 owne=0.95 valu=1.00 |
| BCH.BK | TH | 69 | — | 11.65 | 5.95 | 1.96 | prof=0.52 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.51 |
| GLOBAL.BK | TH | 69 | — | 7.22 | 4.64 | 1.56 | prof=0.34 earn=0.94 bala=0.83 moat=0.33 owne=0.95 valu=0.86 |
| CBG.BK | TH | 69 | — | 65.50 | 26.25 | 2.50 | prof=0.74 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.28 |
| TOP.BK | TH | 69 | PASS | 52.25 | 72.93 | 0.72 | prof=0.33 earn=0.94 bala=0.69 moat=0.33 owne=0.95 valu=1.00 |
| NVDA | US | 68 | — | 127.53 | 36.62 | 3.48 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.56 valu=0.33 |
| GILD | US | 68 | — | 166.23 | 56.26 | 2.95 | prof=0.82 earn=0.94 bala=0.96 moat=0.33 owne=0.50 valu=0.39 |
| PLANB.BK | TH | 67 | — | 7.56 | 2.47 | 3.06 | prof=0.50 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.45 |
| BMY | US | 67 | — | 59.90 | 14.28 | 4.19 | prof=0.82 earn=0.70 bala=0.81 moat=0.33 owne=0.50 valu=0.69 |
| BDMS.BK | TH | 67 | — | 20.90 | 8.35 | 2.50 | prof=0.67 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.26 |

## Dossiers — gated names

### BBL.BK (TH) — score 61

- Price 179.00 | IV 257.77 (FCF 497.82 / earn 257.77) | P/IV 0.69
- ROE 8.0% | ROIC — | op-margin CV —
- Net debt/EBITDA — | interest coverage — | FCF+ 100.0% of 4y | NI+ 100.0% of 4y
- Div yield 5.6% (5y avg 3.7%) | insiders 14.1% | P/E 9.1 | P/B 0.58
- Trend: px <200d (rising), >200w, VI+ 0.93 vs VI- 1.05, ADX 12
- Components: profitability=0.26 earnings_consistency=0.94 balance_sheet=0.51 moat_proxies=0.33 owner_alignment=0.71 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### TOP.BK (TH) — score 69

- Price 52.25 | IV 72.93 (FCF 134.96 / earn 72.93) | P/IV 0.72
- ROE 8.5% | ROIC 3.0% | op-margin CV —
- Net debt/EBITDA 2.5 | interest coverage 2.8 | FCF+ 100.0% of 4y | NI+ 100.0% of 4y
- Div yield 5.4% (5y avg 5.0%) | insiders 52.6% | P/E 2.4 | P/B 0.54
- Trend: px <200d (rising), >200w, VI+ 0.76 vs VI- 0.91, ADX 18
- Components: profitability=0.33 earnings_consistency=0.94 balance_sheet=0.69 moat_proxies=0.33 owner_alignment=0.95 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### RCL.BK (TH) — score 74

- Price 38.50 | IV 84.19 (FCF — / earn 84.19) | P/IV 0.46
- ROE 15.3% | ROIC 9.8% | op-margin CV —
- Net debt/EBITDA 0.7 | interest coverage 9.5 | FCF+ 50.0% of 4y | NI+ 100.0% of 4y
- Div yield 6.5% (5y avg 8.3%) | insiders 57.1% | P/E 3.7 | P/B 0.51
- Trend: px >200d (rising), >200w, VI+ 0.99 vs VI- 0.85, ADX 26
- Components: profitability=0.62 earnings_consistency=0.94 balance_sheet=0.82 moat_proxies=0.33 owner_alignment=0.95 valuation=0.85

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### SPALI.BK (TH) — score 60

- Price 15.10 | IV 31.53 (FCF — / earn 31.53) | P/IV 0.48
- ROE 7.5% | ROIC 4.1% | op-margin CV —
- Net debt/EBITDA 4.6 | interest coverage 6.2 | FCF+ 50.0% of 4y | NI+ 100.0% of 4y
- Div yield 8.3% (5y avg 7.1%) | insiders 46.8% | P/E 7.0 | P/B 0.51
- Trend: px <200d (flat/falling), <200w, VI+ 0.99 vs VI- 0.96, ADX 32
- Components: profitability=0.33 earnings_consistency=0.94 balance_sheet=0.42 moat_proxies=0.33 owner_alignment=0.95 valuation=0.85

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### SIRI.BK (TH) — score 62

- Price 1.43 | IV 3.33 (FCF 4.41 / earn 3.33) | P/IV 0.43
- ROE 9.1% | ROIC 2.5% | op-margin CV —
- Net debt/EBITDA 11.4 | interest coverage 8.5 | FCF+ 50.0% of 4y | NI+ 100.0% of 4y
- Div yield 9.1% (5y avg 7.9%) | insiders 21.3% | P/E 5.7 | P/B 0.55
- Trend: px <200d (rising), <200w, VI+ 1.06 vs VI- 0.87, ADX 18
- Components: profitability=0.33 earnings_consistency=0.94 balance_sheet=0.42 moat_proxies=0.33 owner_alignment=0.82 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### AEONTS.BK (TH) — score 65

- Price 89.50 | IV 139.28 (FCF 214.62 / earn 139.28) | P/IV 0.64
- ROE 11.4% | ROIC — | op-margin CV —
- Net debt/EBITDA — | interest coverage — | FCF+ 100.0% of 4y | NI+ 100.0% of 4y
- Div yield 6.7% (5y avg 3.8%) | insiders 67.1% | P/E 7.5 | P/B 0.79
- Trend: px <200d (flat/falling), <200w, VI+ 1.00 vs VI- 0.98, ADX 17
- Components: profitability=0.33 earnings_consistency=0.94 balance_sheet=0.51 moat_proxies=0.33 owner_alignment=0.95 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

## Known data gaps (Phase 0)

- Yahoo `cashflowStatementHistory` module is gutted (netIncome only); FCF/OCF/debt series come from `fundamentals-timeseries` which itself lacks EBITDA, dividends-paid, and ROE fields — EBITDA≈EBIT+D&A, ROE computed, dividends proxied by yield.
- Insider ownership exists for .BK (`heldPercentInsiders`) but US coverage is spotty; auditor churn has no free source.
- Thai universe = top-80 by median daily turnover (siamchart EOD zip), not official SET50/SET100 constituent lists.
- Intrinsic value is a crude FCF-yield heuristic (9% TH / 7% US required yield) — a screening device, not a DCF.
- Fundamentals are current-snapshot only; Layer-4 honest backtest needs point-in-time archives (Phase 1+).
