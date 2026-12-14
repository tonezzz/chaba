---
sym: FPT.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — FPT.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Frasers Property (Thailand) Public Company Limited, together with its subsidiaries, engages in the industrial real estate development business in Thailand. It is also involved in development of investment properties for industrial business; rental and commercial building business; and hotel business. In addition, the company offers residential property development and land allocation services...
- Name: Frasers Property (Thailand) Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 65.8 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 6.36 |
| intrinsic value | 20.92 |
| FCF yield | 26.32% |
| P/E | 7.6 |
| ROE | 5.26% |
| ROIC | 0.87% |
| net debt/EBITDA | 21.8 |
| interest coverage | 0.8 |
| insider % | 83.72% |
| div yield | 5.50% |
| payout | 37.94% |
| subscores | profitability=6.3 / earnings_consistency=15.0 / balance_sheet=8.0 / moat_proxies=7.2 / owner_alignment=10.0 / valuation_mos=19.3 |
| data gaps | no gross margin |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 13.21% | 1/P-E (run-2) |
| FCF yield | 26.32% | run-2 |
| P/B | — | — |
| P/E (ttm) | 7.6 | run-2 |
| div yield (ttm) | 5.50% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 54% of range (lo 5.56 / hi 7.04, last 6.36) | bars |
| 6m momentum (adj) | 2.92% | bars |
| vs sma200 | below | bars |
| mkt cap | 14.75B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
