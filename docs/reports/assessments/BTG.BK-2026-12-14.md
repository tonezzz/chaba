---
sym: BTG.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BTG.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (sector-decay supplement)
- Industry: Farm Products
- Region guess: TH
- Business: Betagro Public Company Limited operates through agro-industrial and food business in Thailand, Southeast Asia, the rest of Asia, and internationally. It operates through four segments: Agro Business, Consumer Food Business, Pet Business, and Others. The company produces and distributes livestock and aquaculture feed under the Betagro, BE-LAC, P-LAC, FARM, Balance, MASTER, BIO, and Amina brand...
- Name: Betagro Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 74.1 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 22.25 |
| intrinsic value | 14.98 |
| FCF yield | 8.59% |
| P/E | 10.8 |
| ROE | 20.73% |
| ROIC | 12.30% |
| net debt/EBITDA | 1.3 |
| interest coverage | 11.5 |
| insider % | — |
| div yield | 6.74% |
| payout | — |
| subscores | profitability=77.1 / earnings_consistency=70.5 / balance_sheet=87.5 / moat_proxies=32.5 / owner_alignment=72.5 / valuation=92.4 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 6.06% | run-1 |
| FCF yield | 8.59% | run-1 |
| P/B | 1.32 | run-1 |
| P/E (ttm) | 10.8 | run-1 |
| div yield (ttm) | 6.74% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=3.25 | vi-flags |
| vs 52w range | 71% of range (lo 15.73 / hi 25.00, last 22.30) | bars |
| 6m momentum (adj) | 10.40% | bars |
| vs sma200 | above | bars |
| mkt cap | 42.65B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
