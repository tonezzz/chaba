---
sym: ICHI.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — ICHI.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Consumer Defensive (sector-decay supplement)
- Industry: Beverages - Non - Alcoholic
- Region guess: TH
- Business: Ichitan Group Public Company Limited engages in the manufacture and sale of beverages in Thailand and internationally. The company offers ready-to-drink green tea under the ICHITAN green tea brand; herbal tea drink under the Yen Yen brand; and Shizuoka Green Tea No Sugar, Shizuoka Green Tea Jasmine No Sugar, and Shizuoka Green Tea Jasmine Mildly Sweet. It also provides Ichitan PH Plus Alkaline...
- Name: Ichitan Group Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 73.4 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 16.65 |
| intrinsic value | 9.53 |
| FCF yield | 5.15% |
| P/E | 17.0 |
| ROE | 23.49% |
| ROIC | 20.06% |
| net debt/EBITDA | -0.1 |
| interest coverage | 1,060.2 |
| insider % | — |
| div yield | 6.01% |
| payout | — |
| subscores | profitability=82.5 / earnings_consistency=94.0 / balance_sheet=100.0 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=42.0 |

## 3. FORENSIC FLAGS

- flag_count=3  worst_severity=medium
- Fired:
  - `accruals_gap` [medium] — NI rose while OCF flat/declined for 2+ consecutive years — earnings quality watch
  - `wc_drift` [medium] — receivables+inventory growing >1.3x revenue for 2+ consecutive years
  - `div_coverage` [medium] — FCF/dividends = 0.79 (annual-3y) (<1.0) — payout exceeds cash generation (BANPU trap)
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.75% | run-1 |
| FCF yield | 5.15% | run-1 |
| P/B | 4.08 | run-1 |
| P/E (ttm) | 17.0 | run-1 |
| div yield (ttm) | 6.01% | run-1 |
| div coverage (FCF/div) | FIRED (medium) — FCF/div=0.79 | vi-flags |
| vs 52w range | 93% of range (lo 11.28 / hi 16.85, last 16.45) | bars |
| 6m momentum (adj) | 31.57% | bars |
| vs sma200 | above | bars |
| mkt cap | 21.64B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
