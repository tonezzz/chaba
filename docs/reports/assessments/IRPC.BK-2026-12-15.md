---
sym: IRPC.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — IRPC.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Energy (scorecard)
- Industry: Oil & Gas Refining & Marketing
- Region guess: TH
- Business: IRPC Public Company Limited, together with its subsidiaries, engages in petroleum and petrochemical business in Thailand, Singapore, and internationally. It offers refinery, lubricant, asphalt, olefins, aromatics, and other petrochemical products; liquefied petroleum gas, naphtha, gasoline, diesel, and Jet A-1 commercial aviation fuel; and high density polyethylene, polypropylene,...
- Name: IRPC Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 43.5 |
| gate | False (run-2 scorecard) |
| mos_flag | True |
| price | 2.02 |
| intrinsic value | 13.89 |
| FCF yield | 55.02% |
| P/E | 2.8 |
| ROE | -5.42% |
| ROIC | -2.40% |
| net debt/EBITDA | 6.8 |
| interest coverage | -1.4 |
| insider % | 51.55% |
| div yield | 2.48% |
| payout | 6.86% |
| subscores | profitability=5.7 / earnings_consistency=0.0 / balance_sheet=5.2 / moat_proxies=2.6 / owner_alignment=10.0 / valuation_mos=20.0 |

Note: alternate scorecard run scores this name 41.1 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=high
- Fired:
  - `earnings_volatility` [high] — NI swings through loss years within window (4/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | -9.45% | run-1 |
| FCF yield | 55.02% | run-2 |
| P/B | 0.51 | run-1 |
| P/E (ttm) | 2.8 | run-2 |
| div yield (ttm) | 2.48% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=24.58 | vi-flags |
| vs 52w range | 51% of range (lo 0.95 / hi 3.20, last 2.10) | bars |
| 6m momentum (adj) | 16.23% | bars |
| vs sma200 | below | bars |
| mkt cap | 41.23B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
