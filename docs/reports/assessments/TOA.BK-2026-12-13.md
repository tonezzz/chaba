---
sym: TOA.BK
date: 2026-12-13
verdict: "watch"
verdict_date: 2026-12-13
watch_price_below: 14.0
generated_by: scripts/vi-assess.py
---

# VI assessment — TOA.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Basic Materials (scorecard)
- Industry: Specialty Chemicals
- Region guess: TH
- Business: TOA Paint (Thailand) Public Company Limited, together with its subsidiaries, manufactures and distributes paints and chemicals in Thailand, Vietnam, Laos, Myanmar, Cambodia, Indonesia, and Malaysia. It offers construction chemicals, special paints, gypsum, hardware and power tools, and tile products, as well as decorative, metal, wood, and heavy-duty coatings. The company also provides...
- Name: TOA Paint (Thailand) Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 93.3 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 15.65 |
| intrinsic value | 21.12 |
| FCF yield | 10.79% |
| P/E | 9.6 |
| ROE | 20.12% |
| ROIC | 24.03% |
| net debt/EBITDA | -0.6 |
| interest coverage | 88.3 |
| insider % | 75.00% |
| div yield | 4.86% |
| payout | 47.38% |
| subscores | profitability=19.6 / earnings_consistency=15.0 / balance_sheet=20.0 / moat_proxies=9.9 / owner_alignment=10.0 / valuation_mos=18.8 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 10.42% | 1/P-E (run-2) |
| FCF yield | 10.79% | run-2 |
| P/B | — | — |
| P/E (ttm) | 9.6 | run-2 |
| div yield (ttm) | 4.86% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 89% of range (lo 11.41 / hi 16.19, last 15.65) | bars |
| 6m momentum (adj) | 31.50% | bars |
| vs sma200 | above | bars |
| mkt cap | 30.34B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  **[x] watch**  `[ ] reject`
- Size / entry plan: n/a (watch — no position)
- What would change my mind: a pullback toward ~13-14 THB, OR two more quarters of earnings growth proving the rally is deserved. (Tony verdict 2026-12-13, agreed with Devin suggestion.)
- What would change my mind:

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
