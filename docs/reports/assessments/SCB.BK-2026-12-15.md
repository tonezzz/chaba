---
sym: SCB.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — SCB.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Financial Services (scorecard)
- Industry: Banks - Regional
- Region guess: TH
- Business: SCB X Public Company Limited engages in the banking, consumer and digital finance, and platform and technology businesses in Thailand and internationally. It operates through Corporate, SME, Retail, and Others segments. The company offers commercial banking and associated financial management services; CardX for credit and personal loans; AutoX for vehicle title loans; MONIX for digital...
- Name: SCB X Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 62.0 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 153.50 |
| intrinsic value | 176.29 |
| FCF yield | 9.19% |
| P/E | 12.3 |
| ROE | 9.59% |
| ROIC | 0.00% |
| net debt/EBITDA | — |
| interest coverage | — |
| insider % | 49.89% |
| div yield | 7.35% |
| payout | 90.17% |
| subscores | profitability=11.0 / earnings_consistency=15.0 / balance_sheet=3.5 / moat_proxies=7.4 / owner_alignment=7.0 / valuation_mos=18.1 |
| data gaps | no EBITDA |

Note: alternate scorecard run scores this name 56.7 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `wc_drift` [medium] — receivables+inventory growing >1.3x revenue for 2+ consecutive years
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 8.70% | run-1 |
| FCF yield | 9.19% | run-2 |
| P/B | 1.07 | run-1 |
| P/E (ttm) | 12.3 | run-2 |
| div yield (ttm) | 7.35% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=5.48 | vi-flags |
| vs 52w range | 83% of range (lo 120.08 / hi 158.00, last 151.50) | bars |
| 6m momentum (adj) | 11.65% | bars |
| vs sma200 | above | bars |
| mkt cap | 516.85B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
