---
sym: OR.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — OR.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Energy (scorecard)
- Industry: Oil & Gas Refining & Marketing
- Region guess: TH
- Business: PTT Oil and Retail Business Public Company Limited, together with its subsidiaries, engages in the commercial and retail marketing of petroleum products and other services in Thailand and internationally. It operates through Mobility Business, Lifestyle Business, and Global Business segments. The company provides lube oil blending and bottling, fuel-related services, human resources management...
- Name: PTT Oil and Retail Business Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`vi-score-incremental-2026-12-19.json`, 2026-12-19)

| field | value |
|---|---|
| score | 72.0 |
| gate | False (scorecard vi-score-incremental-2026-12-19.json) |
| mos_flag | False |
| price | 12.25 |
| intrinsic value | 9.27 |
| FCF yield | 9.91% |
| P/E | 19.8 |
| ROE | 9.94% |
| ROIC | 8.32% |
| net debt/EBITDA | -0.4 |
| interest coverage | 12.2 |
| insider % | 79.06% |
| div yield | 4.90% |
| payout | — |
| subscores | profitability=46.5 / earnings_consistency=94.0 / balance_sheet=91.2 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=79.8 |

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- score_sanity: clean — bounds/plausibility/drift checks all pass (or name not in a committed scorecard)
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 5.06% | 1/P-E (run-2) |
| FCF yield | 9.91% | run-2 |
| P/B | — | — |
| P/E (ttm) | 19.8 | run-2 |
| div yield (ttm) | 4.90% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=2.66 | vi-flags |
| vs 52w range | 35% of range (lo 10.84 / hi 14.92, last 12.25) | bars |
| 6m momentum (adj) | 3.67% | bars |
| vs sma200 | above | bars |
| mkt cap | 147.00B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
