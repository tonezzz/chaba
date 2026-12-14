---
sym: COM7.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — COM7.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Consumer Cyclical` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Consumer Cyclical (scorecard)  ⚠ inverted
- Industry: Specialty Retail
- Region guess: TH
- Business: Com7 Public Company Limited, together with its subsidiaries, engages in the retail business of information technology (IT) products in Thailand. It sells IT products, desktop computers, mobile phones, and accessories. The company also provides repair services for IT gadgets; financial services for mobiles, and other related services, as well as sells pet feeds. In addition, it is involved in...
- Name: Com7 Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 86.6 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 30.20 |
| intrinsic value | 25.44 |
| FCF yield | 6.74% |
| P/E | 14.0 |
| ROE | 37.44% |
| ROIC | 19.27% |
| net debt/EBITDA | 1.4 |
| interest coverage | 18.4 |
| insider % | 61.34% |
| div yield | 3.64% |
| payout | 51.16% |
| subscores | profitability=19.9 / earnings_consistency=15.0 / balance_sheet=18.5 / moat_proxies=7.5 / owner_alignment=10.0 / valuation_mos=15.7 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 7.12% | 1/P-E (run-2) |
| FCF yield | 6.74% | run-2 |
| P/B | — | — |
| P/E (ttm) | 14.0 | run-2 |
| div yield (ttm) | 3.64% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 82% of range (lo 17.50 / hi 33.50, last 30.60) | bars |
| 6m momentum (adj) | 14.39% | bars |
| vs sma200 | above | bars |
| mkt cap | 72.15B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
