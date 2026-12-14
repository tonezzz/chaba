---
sym: AEONTS.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — AEONTS.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Holding**: yes (vi-paper-ledger position).

## 1. BUSINESS

- Sector: Financial Services (sector-decay supplement)
- Industry: Credit Services
- Region guess: TH
- Business: AEON Thana Sinsap (Thailand) Public Company Limited provides various retail finance services in Thailand and internationally. It operates through Retail Finance Services and Other Business segments. The company offers credit cards, hire purchase, personal loans, and other services; and debt collection and insurance brokerage services, as well as microfinance services. In addition, it engages...
- Name: AEON Thana Sinsap (Thailand) Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 65.2 |
| gate | True (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | True |
| price | 89.50 |
| intrinsic value | 139.28 |
| FCF yield | 21.58% |
| P/E | 7.5 |
| ROE | 11.38% |
| ROIC | — |
| net debt/EBITDA | — |
| interest coverage | — |
| insider % | — |
| div yield | 6.70% |
| payout | — |
| subscores | profitability=33.1 / earnings_consistency=94.0 / balance_sheet=50.5 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=100.0 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `wc_drift` [medium] — receivables+inventory growing >1.3x revenue for 2+ consecutive years
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 14.01% | run-1 |
| FCF yield | 21.58% | run-1 |
| P/B | 0.79 | run-1 |
| P/E (ttm) | 7.5 | run-1 |
| div yield (ttm) | 6.70% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=3.39 | vi-flags |
| vs 52w range | 30% of range (lo 81.98 / hi 106.91, last 89.50) | bars |
| 6m momentum (adj) | -1.32% | bars |
| vs sma200 | below | bars |
| mkt cap | 21.93B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
