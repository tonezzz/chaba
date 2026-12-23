---
sym: THAI.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — THAI.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (sector-decay supplement)
- Industry: Airlines
- Region guess: TH
- Business: Thai Airways International Public Company Limited, together with its subsidiaries, engages in the airline business and business units related directly with transportation in Thailand and internationally. It operates through three segments: Air Transportation Activities, Business Units, and Other Activities. The Air Transportation Activities segment provides passenger, freight, and mail...
- Name: Thai Airways International Public Company Limited

## 2. SCORECARD

Source: `run-1` scorecard (`2026-12-12-vi-score-phase0.json`, 2026-12-12)

| field | value |
|---|---|
| score | 73.9 |
| gate | False (run-1 scorecard (computed: score>=60 & MOS)) |
| mos_flag | False |
| price | 4.84 |
| intrinsic value | 4.20 |
| FCF yield | 28.43% |
| P/E | 8.6 |
| ROE | 40.76% |
| ROIC | 22.19% |
| net debt/EBITDA | 0.7 |
| interest coverage | 2.6 |
| insider % | — |
| div yield | 4.34% |
| payout | — |
| subscores | profitability=82.5 / earnings_consistency=47.0 / balance_sheet=87.9 / moat_proxies=32.5 / owner_alignment=95.0 / valuation=91.7 |

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=medium
- Fired:
  - `earnings_volatility` [medium] — NI swings through loss years within window (2/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'medium' showed fwd-12m excess 2.91% vs benchmark (n=177, hit 54%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 7.80% | run-1 |
| FCF yield | 28.43% | run-1 |
| P/B | 1.66 | run-1 |
| P/E (ttm) | 8.6 | run-1 |
| div yield (ttm) | 4.34% | run-1 |
| div coverage (FCF/div) | clean — FCF/div=2406113.72 | vi-flags |
| vs 52w range | 4% of range (lo 4.84 / hi 8.74, last 5.00) | bars |
| 6m momentum (adj) | -25.93% | bars |
| vs sma200 | below | bars |
| mkt cap | 136.99B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
