---
sym: BJC.BK
date: 2026-12-13
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — BJC.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Conglomerates
- Region guess: TH
- Business: Berli Jucker Public Company Limited manufactures, distributes, and services for packaging, consumer, healthcare and technical, and modern retail supply chain businesses in Thailand. It designs, manufactures, markets, and distributes glass, aluminum cans, and plastic packaging products. The company also provides Cellox facial tissues and toilet paper, Zilk toilet papers, Maxmo multi-purpose...
- Name: Berli Jucker Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 65.0 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 21.70 |
| intrinsic value | 33.61 |
| FCF yield | 12.39% |
| P/E | 13.4 |
| ROE | 3.33% |
| ROIC | -0.20% |
| net debt/EBITDA | 18.4 |
| interest coverage | -0.1 |
| insider % | 81.05% |
| div yield | 2.44% |
| payout | 32.75% |
| subscores | profitability=7.6 / earnings_consistency=15.0 / balance_sheet=7.0 / moat_proxies=7.6 / owner_alignment=10.0 / valuation_mos=17.8 |

Note: alternate scorecard run scores this name 57.5 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 4.91% | run-1 |
| FCF yield | 12.39% | run-2 |
| P/B | 0.73 | run-1 |
| P/E (ttm) | 13.4 | run-2 |
| div yield (ttm) | 2.44% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=4.09 | vi-flags |
| vs 52w range | 95% of range (lo 12.83 / hi 22.20, last 21.70) | bars |
| 6m momentum (adj) | 56.65% | bars |
| vs sma200 | above | bars |
| mkt cap | 86.97B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
