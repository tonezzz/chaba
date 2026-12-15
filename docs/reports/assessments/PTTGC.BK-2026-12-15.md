---
sym: PTTGC.BK
date: 2026-12-15
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — PTTGC.BK

Draft generated 2026-12-15 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Basic Materials (scorecard)
- Industry: Chemicals
- Region guess: TH
- Business: PTT Global Chemical Public Company Limited operates as a chemical company in Thailand and internationally. It operates through six segments: Upstream, Intermediates, Polymers and Chemicals, Bio and Circularity, Performance Chemicals, and Service and Others. The company offers chemical products, such as petroleum, olefins, aromatics, purified terephthalic acid (PTA), EO-based performance,...
- Name: PTT Global Chemical Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 45.8 |
| gate | False (run-2 scorecard) |
| mos_flag | True |
| price | 37.40 |
| intrinsic value | 74.31 |
| FCF yield | 15.90% |
| P/E | 10.5 |
| ROE | -5.04% |
| ROIC | -1.41% |
| net debt/EBITDA | 9.0 |
| interest coverage | -1.0 |
| insider % | 54.02% |
| div yield | 2.94% |
| payout | 31.00% |
| subscores | profitability=4.7 / earnings_consistency=3.8 / balance_sheet=5.2 / moat_proxies=3.6 / owner_alignment=10.0 / valuation_mos=18.5 |

Note: alternate scorecard run scores this name 44.4 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=1  worst_severity=high
- Fired:
  - `earnings_volatility` [high] — NI swings through loss years within window (3/5y non-positive) — cyclical earnings, scorer-v2 input
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'high' showed fwd-12m excess -3.66% vs benchmark (n=250, hit 51%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | -8.58% | run-1 |
| FCF yield | 15.90% | run-2 |
| P/B | 0.54 | run-1 |
| P/E (ttm) | 10.5 | run-2 |
| div yield (ttm) | 2.94% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=9.87 | vi-flags |
| vs 52w range | 54% of range (lo 18.98 / hi 54.25, last 38.10) | bars |
| 6m momentum (adj) | 15.26% | bars |
| vs sma200 | below | bars |
| mkt cap | 168.63B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
