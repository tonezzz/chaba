---
sym: AP.BK
date: 2026-12-19
verdict: ""
generated_by: scripts/vi-assess.py
sanity_worst: warn
sanity_flags: ["model_may_not_fit_sector"]
---

# VI assessment — AP.BK

Draft generated 2026-12-19 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: AP (Thailand) Public Company Limited, together with its subsidiaries, engages in the provision of real estate development business in Thailand. It operates through three segments: LowRise, HighRise, and Other. The LowRise segment is involved in the development of single detached houses and townhouses. The HighRise segment develops condominiums. The Other segment provides after-sales,...
- Name: AP (Thailand) Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 77.7 |
| gate | False (scorecard 2026-12-12-vi-score-phase0-run2.json) |
| mos_flag | False |
| price | 8.38 |
| intrinsic value | 7.10 |
| FCF yield | 6.78% |
| P/E | 5.9 |
| ROE | 9.37% |
| ROIC | 5.14% |
| net debt/EBITDA | 5.4 |
| interest coverage | 9.0 |
| insider % | 29.18% |
| div yield | 6.21% |
| payout | 36.65% |
| subscores | profitability=13.9 / earnings_consistency=15.0 / balance_sheet=9.5 / moat_proxies=11.4 / owner_alignment=10.0 / valuation_mos=17.9 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- score_sanity: worst=warn — `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mi (scorer-sanity harness; degenerate = do not trust the score)
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 16.83% | 1/P-E (run-2) |
| FCF yield | 6.78% | run-2 |
| P/B | — | — |
| P/E (ttm) | 5.9 | run-2 |
| div yield (ttm) | 6.21% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 74% of range (lo 6.95 / hi 8.97, last 8.44) | bars |
| 6m momentum (adj) | 17.22% | bars |
| vs sma200 | above | bars |
| mkt cap | 26.55B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`
- Size / entry plan:
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
