# VI-Quant Phase 0 — business scorecard

Generated: 2026-12-12 14:38 UTC

Layer-1 machine score (0-100) over the liquid SET + S&P500/N100 universe. Output is a **candidate review list** — moat/scuttlebutt depth is the human layer, not auto-scored.

Gate: `score >= 60 AND price <= 0.77 * intrinsic value` (IV = FCF/share / 8% owner-earnings yield — V0 heuristic).

## Candidates (gate pass)

| sym | score | price | IV | OE yld | P/E | ROE | ND/EBITDA | insider | div yld |
|---|---|---|---|---|---|---|---|---|---|
| TOA.BK | 93.3 | 15.65 | 21.12 | 10.79% | 9.6 | 20.12% | -0.6x | 75.00% | 4.86% |
| PYPL | 91.6 | 55.49 | 78.75 | 11.35% | 10.7 | 25.83% | 0.3x | 0.73% | 1.01% |
| INTU | 90.5 | 277.49 | 408.82 | 11.79% | 15.8 | 24.04% | 0.5x | 2.28% | 1.99% |
| CRM | 88.9 | 164.55 | 226.16 | 11.00% | 14.7 | 12.61% | 0.8x | 3.71% | 1.07% |
| AMATA.BK | 87.5 | 24.50 | 85.13 | 27.80% | 5.3 | 13.38% | 3.5x | 40.59% | 5.51% |
| CPN.BK | 85.7 | 64.75 | 102.72 | 12.69% | 14.9 | 17.15% | 3.7x | 49.68% | 3.71% |
| CMCSA | 83.3 | 26.38 | 67.89 | 20.59% | 8.3 | 20.64% | 2.4x | 0.76% | 5.00% |
| SYNTEC.BK | 80.3 | 1.73 | 4.40 | 20.34% | 4.3 | 9.81% | 0.9x | 58.33% | 6.94% |
| PTT.BK | 76.2 | 37.80 | 56.31 | 11.92% | 7.5 | 8.00% | 2.0x | 56.71% | 7.41% |
| GLOBAL.BK | 75.3 | 7.22 | 10.57 | 11.72% | 14.7 | 7.69% | 2.6x | 72.09% | 2.55% |
| MINT.BK | 72.9 | 23.35 | 52.78 | 18.08% | 16.0 | 10.09% | 4.5x | 53.64% | 3.00% |
| QH.BK | 72.4 | 1.37 | 4.28 | 24.99% | 8.1 | 5.71% | 12.9x | 38.41% | 6.57% |
| T | 72.4 | 22.53 | 36.08 | 12.81% | 12.0 | 19.86% | 3.0x | 0.11% | 4.93% |
| TOP.BK | 70.0 | 52.25 | 213.26 | 32.65% | 2.4 | 8.48% | 4.0x | 52.59% | 5.36% |
| CK.BK | 68.8 | 17.05 | 59.63 | 27.98% | 10.0 | 11.82% | 14.7x | 37.13% | 2.35% |
| BBL.BK | 67.2 | 179.00 | 301.27 | 13.46% | 9.1 | 8.02% | — | 14.15% | 5.59% |
| GPSC.BK | 66.8 | 49.70 | 83.35 | 13.42% | 14.2 | 6.13% | 6.2x | 79.49% | 3.02% |
| CRC.BK | 66.5 | 29.00 | 44.08 | 12.16% | 19.7 | 11.32% | 13.4x | 59.26% | 1.83% |
| FPT.BK | 65.8 | 6.36 | 20.92 | 26.32% | 7.6 | 5.26% | 21.8x | 83.72% | 5.50% |
| BJC.BK | 65.0 | 21.70 | 33.61 | 12.39% | 13.4 | 3.33% | 18.4x | 81.05% | 2.44% |

## Top 25 by score (gate or not)

| sym | score | gate | sector | sub-scores (prof/earn/bs/moat/own/val) | gaps |
|---|---|---|---|---|---|
| TOA.BK | 93.3 | YES | Basic Materials | 19.6/15.0/20.0/9.9/10.0/18.8 | — |
| PYPL | 91.6 | YES | Financial Services | 19.7/15.0/20.0/12.3/6.1/18.5 | — |
| INTU | 90.5 | YES | Technology | 19.9/15.0/20.0/12.0/6.5/17.1 | — |
| CRM | 88.9 | YES | Technology | 17.7/15.0/20.0/12.1/6.7/17.4 | — |
| ACN | 88.5 | no | Technology | 20.0/15.0/20.0/10.9/6.0/16.6 | — |
| AMATA.BK | 87.5 | YES | Real Estate | 17.8/15.0/13.0/11.8/10.0/19.9 | — |
| COM7.BK | 86.6 | no | Consumer Cyclical | 19.9/15.0/18.5/7.5/10.0/15.7 | — |
| QCOM | 85.8 | no | Technology | 19.5/15.0/19.9/11.5/6.0/13.9 | — |
| CPN.BK | 85.7 | YES | Real Estate | 18.0/15.0/13.0/12.3/10.0/17.4 | — |
| PTTEP.BK | 85.7 | no | Energy | 18.1/15.0/20.0/7.5/10.0/15.1 | — |
| ADVANC.BK | 83.9 | no | Communication Services | 19.8/15.0/18.7/7.5/7.0/15.9 | — |
| HMPRO.BK | 83.4 | no | Consumer Cyclical | 20.0/15.0/17.2/6.1/10.0/15.1 | — |
| HON | 83.4 | no | Industrials | 19.9/15.0/13.2/11.7/6.0/17.6 | — |
| CMCSA | 83.3 | YES | Communication Services | 18.4/15.0/14.6/10.0/6.2/19.1 | — |
| NVDA | 83.1 | no | Technology | 19.4/15.0/20.0/11.5/6.8/10.4 | — |
| BH.BK | 82.0 | no | Healthcare | 19.9/15.0/20.0/8.5/8.7/9.9 | — |
| ADP | 81.1 | no | Technology | 20.0/15.0/20.0/12.3/6.0/7.8 | — |
| BDMS.BK | 81.0 | no | Healthcare | 19.9/15.0/20.0/7.0/10.0/9.1 | — |
| SYNTEC.BK | 80.3 | YES | Industrials | 13.5/12.0/20.0/4.8/10.0/20.0 | no gross margin |
| NFLX | 79.9 | no | Communication Services | 19.7/15.0/20.0/12.0/3.1/10.1 | — |
| PLANB.BK | 79.3 | no | Communication Services | 17.0/15.0/20.0/6.7/7.0/13.6 | — |
| PG | 79.2 | no | Consumer Defensive | 20.0/15.0/19.7/10.5/6.0/8.0 | — |
| ITC.BK | 79.0 | no | Consumer Defensive | 18.5/15.0/20.0/8.2/7.0/10.3 | — |
| CPALL.BK | 78.7 | no | Consumer Defensive | 18.2/15.0/11.3/7.0/10.0/17.2 | — |
| RCL.BK | 78.7 | no | Industrials | 16.9/15.0/16.5/2.5/10.0/17.8 | no gross margin |

## Data-source gaps / caveats

- Yahoo `balanceSheetHistory`/`cashflowStatementHistory` quoteSummary modules return skeleton-only rows (fields empty) as of 2026-12-12; all history comes from the `fundamentals-timeseries` endpoint + `incomeStatementHistory`.
- Fundamentals are a **current snapshot** — fine for screening, NOT for honest backtesting (Layer 4 needs archived snapshots or a point-in-time source).
- `annualTotalRevenue` is not exposed by timeseries; revenue comes from `incomeStatementHistory` (4 fiscal years only).
- EBITDA is approximated as operatingIncome + |D&A|; `financialData.ebitda` (TTM snapshot) used as fallback.
- Insider %, dividend yield, P/E are Yahoo `defaultKeyStatistics`/`summaryDetail` snapshots; auditor churn and real scuttlebutt are out of scope.
- Intrinsic value is a V0 heuristic (owner earnings/share ÷ 8%; FCF for non-financials, net income for Financial Services sector); treat MOS flags as triage, not valuation truth.
- Survivorship bias: universe = currently-listed liquid names.
