---
sym: TFG.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — TFG.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (sector-decay supplement)
- Industry: Farm Products
- Region guess: TH
- Business: Thaifoods Group Public Company Limited, together with its subsidiaries, engages in the production and distribution of chicken and swine products in Thailand, Vietnam, Japan, and internationally. It operates through five segments: Poultry Business, Swine Business, Feed Mill Business, Retail Business, and Other Businesses. The company offers frozen chicken products; and processed foods,...
- Name: Thaifoods Group Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 77.6 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 9.80 |
| intrinsic value | 6.10 |
| FCF yield | 11.58% |
| P/E | 8.8 |
| ROE | 37.05% |
| ROIC | 20.58% |
| net debt/EBITDA | 1.0 |
| interest coverage | 12.5 |
| insider % | — |
| div yield | 7.24% |
| payout | — |
| subscores | profitability=82.5 / earnings_consistency=70.5 / balance_sheet=99.7 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=80.9 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (1/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.60% | run-1 |
| FCF yield | 11.58% | run-1 |
| P/B | 2.53 | run-1 |
| P/E (ttm) | 8.8 | run-1 |
| div yield (ttm) | 7.24% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=3.40 | vi-flags |
| vs 52w range | 84% of range (lo 4.03 / hi 10.83, last 9.72) | bars |
| 6m momentum (adj) | 9.88% | bars |
| vs sma200 | above | bars |
| mkt cap | 58.18B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
