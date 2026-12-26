# VI-Quant Hybrid — Phase 0 scorecard (2026-12-25)

Universe: 80 liquid SET names (siamchart turnover rank) + 0 US large caps. Scored 14; **2 pass the gate** (score≥60 AND price ≤ 77% of intrinsic value).

Data: Yahoo quoteSummary + fundamentals-timeseries (crumb auth) for annual fundamentals; Yahoo chart API for prices/trend. Thai cash-flow statement module is gutted upstream — FCF comes from the timeseries endpoint. See docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.

## Gated candidates (score + MOS)

| Sym | Region | Score | Price | IV | P/IV | FCF yld | ROE | NetD/EBITDA | Int cov | >200d | VI+/VI- | ADX |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TOP.BK | TH | 69 | 52.25 | 72.93 | 0.72 | 23.2% | 8.5% | 2.5 | 2.8 | — | —/— | — |
| BBL.BK | TH | 61 | 179.00 | 257.77 | 0.69 | 25.0% | 8.0% | — | — | — | —/— | — |

## Top 25 by score (regardless of gate)

| Sym | Region | Score | Gate | Price | IV | P/IV | Components |
|---|---|---|---|---|---|---|---|
| OSP.BK | TH | 73 | — | 21.65 | 9.50 | 2.28 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.40 |
| CBG.BK | TH | 69 | — | 65.50 | 26.25 | 2.50 | prof=0.74 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.28 |
| TOP.BK | TH | 69 | PASS | 52.25 | 72.93 | 0.72 | prof=0.33 earn=0.94 bala=0.69 moat=0.33 owne=0.95 valu=1.00 |
| DELTA.BK | TH | 66 | — | 169.00 | 9.24 | 18.28 | prof=0.82 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.04 |
| BBL.BK | TH | 61 | PASS | 179.00 | 257.77 | 0.69 | prof=0.26 earn=0.94 bala=0.51 moat=0.33 owne=0.71 valu=1.00 |
| TISCO.BK | TH | 61 | — | 125.00 | 96.50 | 1.30 | prof=0.42 earn=0.94 bala=0.51 moat=0.33 owne=0.86 valu=0.76 |
| KCE.BK | TH | 60 | — | 51.50 | 13.16 | 3.91 | prof=0.34 earn=0.94 bala=1.00 moat=0.33 owne=0.95 valu=0.26 |
| KTB.BK | TH | 60 | — | 42.60 | 34.71 | 1.23 | prof=0.31 earn=0.94 bala=0.33 moat=0.33 owne=0.95 valu=0.92 |
| KBANK.BK | TH | 60 | — | 248.00 | 221.31 | 1.12 | prof=0.27 earn=0.94 bala=0.42 moat=0.33 owne=0.74 valu=0.97 |
| GPSC.BK | TH | 59 | — | 49.70 | 18.59 | 2.67 | prof=0.28 earn=0.94 bala=0.38 moat=0.33 owne=0.95 valu=0.89 |
| SCB.BK | TH | 57 | — | 153.50 | 86.81 | 1.77 | prof=0.29 earn=0.94 bala=0.33 moat=0.33 owne=0.95 valu=0.79 |
| EGCO.BK | TH | 56 | — | 133.00 | 12.34 | 10.77 | prof=0.20 earn=0.70 bala=0.37 moat=0.33 owne=0.95 valu=1.00 |
| PTTGC.BK | TH | 44 | — | 37.40 | 59.10 | 0.63 | prof=0.07 earn=0.23 bala=0.26 moat=0.33 owne=0.95 valu=0.99 |
| IVL.BK | TH | 43 | — | 22.20 | 47.93 | 0.46 | prof=0.07 earn=0.23 bala=0.35 moat=0.33 owne=0.95 valu=0.82 |

## Dossiers — gated names

### TOP.BK (TH) — score 69

- Price 52.25 | IV 72.93 (FCF 134.96 / earn 72.93) | P/IV 0.72
- ROE 8.5% | ROIC 3.0% | op-margin CV —
- Net debt/EBITDA 2.5 | interest coverage 2.8 | FCF+ 100.0% of 4y | NI+ 100.0% of 4y | NI swing 3.3x
- Div yield 5.4% (5y avg 5.0%) | insiders 52.6% | P/E 2.4 | P/B 0.54
- Trend: px <200d (flat/falling), <200w, VI+ — vs VI- —, ADX —
- Components: profitability=0.33 earnings_consistency=0.94 balance_sheet=0.69 moat_proxies=0.33 owner_alignment=0.95 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

### BBL.BK (TH) — score 61

- Price 179.00 | IV 257.77 (FCF 497.82 / earn 257.77) | P/IV 0.69
- ROE 8.0% | ROIC — | op-margin CV —
- Net debt/EBITDA — | interest coverage — | FCF+ 100.0% of 4y | NI+ 100.0% of 4y | NI swing 1.6x
- Div yield 5.6% (5y avg 3.7%) | insiders 14.1% | P/E 9.1 | P/B 0.58
- Trend: px <200d (flat/falling), <200w, VI+ — vs VI- —, ADX —
- Components: profitability=0.26 earnings_consistency=0.94 balance_sheet=0.51 moat_proxies=0.33 owner_alignment=0.71 valuation=1.00

> Scuttlebutt needed: moat durability, owner quality, earnings-quality flags (accruals), segment mix.

## Known data gaps (Phase 0)

- Yahoo `cashflowStatementHistory` module is gutted (netIncome only); FCF/OCF/debt series come from `fundamentals-timeseries` which itself lacks EBITDA, dividends-paid, and ROE fields — EBITDA≈EBIT+D&A, ROE computed, dividends proxied by yield.
- Insider ownership exists for .BK (`heldPercentInsiders`) but US coverage is spotty; auditor churn has no free source.
- Thai universe = top-80 by median daily turnover (siamchart EOD zip), not official SET50/SET100 constituent lists.
- Intrinsic value is a crude FCF-yield heuristic (9% TH / 7% US required yield) — a screening device, not a DCF.
- Fundamentals are current-snapshot only; Layer-4 honest backtest needs point-in-time archives (Phase 1+).
