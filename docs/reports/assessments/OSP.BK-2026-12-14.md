---
sym: OSP.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — OSP.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (sector-decay supplement)
- Industry: Beverages - Non - Alcoholic
- Region guess: TH
- Business: Osotspa Public Company Limited, along with its subsidiaries, manufactures and distributes energy drinks and personal care products in Thailand and internationally. It operates through three segments: Beverage, Personal Care, and Others. The company offers energy and sport drinks under the M-150, Lipo, Som in Sum, M-Sport, Shark, and White Shark brands; and functional drinks under the C-Vitt,...
- Name: Osotspa Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 72.9 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 21.65 |
| intrinsic value | 9.50 |
| FCF yield | 4.64% |
| P/E | 16.8 |
| ROE | 21.73% |
| ROIC | 20.41% |
| net debt/EBITDA | -0.5 |
| interest coverage | 35.2 |
| insider % | — |
| div yield | 4.16% |
| payout | — |
| subscores | profitability=82.5 / earnings_consistency=94.0 / balance_sheet=100.0 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=39.5 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `div_coverage` [medium] — FCF/dividends = 0.97 (annual-3y) (<1.0) — payout exceeds cash generation (BANPU trap)
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 3.95% | run-1 |
| FCF yield | 4.64% | run-1 |
| P/B | 4.03 | run-1 |
| P/E (ttm) | 16.8 | run-1 |
| div yield (ttm) | 4.16% | run-1 |
| div coverage (FCF/div) | FIRED (medium) — FCF/div=0.97 | vi-flags |
| vs 52w range | 96% of range (lo 13.28 / hi 21.65, last 21.30) | bars |
| 6m momentum (adj) | 42.79% | bars |
| vs sma200 | above | bars |
| mkt cap | 65.03B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
