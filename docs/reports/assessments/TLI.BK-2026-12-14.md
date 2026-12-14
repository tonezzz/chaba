---
sym: TLI.BK
date: 2026-12-14
verdict: ""
generated_by: scripts/vi-assess.py
---

# VI assessment — TLI.BK

Draft generated 2026-12-14 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Financial Services (scorecard)
- Industry: Insurance - Life
- Region guess: TH
- Business: Thai Life Insurance Public Company Limited provides life insurance products in Thailand. It operates in two segments, Agent Channel and Partnership and Other Channels. The company offers life and saving products, including whole life, endowment, annuity, term life, unit link, and universal life; other products, such as personal accident and yearly renewable term, as well as credit life; and...
- Name: Thai Life Insurance Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 73.1 |
| gate | False (run-2 scorecard) |
| mos_flag | False |
| price | 10.75 |
| intrinsic value | 12.97 |
| FCF yield | 9.65% |
| P/E | 10.8 |
| ROE | 7.69% |
| ROIC | — |
| net debt/EBITDA | -0.5 |
| interest coverage | — |
| insider % | 68.79% |
| div yield | 7.91% |
| payout | 85.09% |
| subscores | profitability=9.9 / earnings_consistency=15.0 / balance_sheet=12.2 / moat_proxies=7.5 / owner_alignment=10.0 / valuation_mos=18.5 |
| data gaps | no ROIC, no gross margin |

Note: alternate scorecard run scores this name 56.2 (scorer versions differ — treat deltas >5pts as noise, not signal).

## 3. FORENSIC FLAGS

- flag_count=0  worst_severity=none
- No severity flags fired.
- Info signals (not flags): capex_trajectory
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 9.47% | run-1 |
| FCF yield | 9.65% | run-2 |
| P/B | 0.95 | run-1 |
| P/E (ttm) | 10.8 | run-2 |
| div yield (ttm) | 7.91% | run-2 |
| div coverage (FCF/div) | clean — FCF/div=1.01 | vi-flags |
| vs 52w range | 72% of range (lo 8.35 / hi 11.74, last 10.80) | bars |
| 6m momentum (adj) | -2.30% | bars |
| vs sma200 | below | bars |
| mkt cap | 123.09B THB | run-1 |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
