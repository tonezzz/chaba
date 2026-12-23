---
sym: KTB.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — KTB.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Financial Services (scorecard)
- Industry: Banks - Regional
- Region guess: TH
- Business: Krung Thai Bank Public Company Limited, together with its subsidiaries, engages in commercial banking business in Thailand and internationally. The company operates through three segments: Retail Banking, Business Banking, and Money Management and Investment. It offers personal banking products and services, including current, fixed deposit, and savings accounts; foreign currency and tax-free...
- Name: Krung Thai Bank Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 65.3 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 42.60 |
| intrinsic value | 43.14 |
| FCF yield | 8.10% |
| P/E | 12.4 |
| ROE | 10.39% |
| ROIC | 0.00% |
| net debt/EBITDA | — |
| interest coverage | — |
| insider % | 59.40% |
| div yield | 4.98% |
| payout | 74.39% |
| subscores | profitability=11.4 / earnings_consistency=15.0 / balance_sheet=3.5 / moat_proxies=7.4 / owner_alignment=10.0 / valuation_mos=18.0 |
| data gaps | no EBITDA |

Note: alternate scorecard run scores this name 59.6 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 7.33% | run-1 |
| FCF yield | 8.10% | run-2 |
| P/B | 1.30 | run-1 |
| P/E (ttm) | 12.4 | run-2 |
| div yield (ttm) | 4.98% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=6.25 | vi-flags |
| vs 52w range | 88% of range (lo 25.48 / hi 45.02, last 42.70) | bars |
| 6m momentum (adj) | 25.09% | bars |
| vs sma200 | above | bars |
| mkt cap | 595.38B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
