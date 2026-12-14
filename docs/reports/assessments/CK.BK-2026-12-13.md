---
sym: CK.BK
date: 2026-12-13
verdict: "watch"
generated_by: scripts/vi-assess.py
---

# VI assessment — CK.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Engineering & Construction
- Region guess: TH
- Business: CH. Karnchang Public Company Limited, together with its subsidiaries, provides construction services in Thailand and the Lao People's Democratic Republic. It operates through two segments, Construction and Related Service and Investment in Infrastructure Business. The company engages in the construction of mass rapid transit systems, airports, roads and expressways, energy projects, water...
- Name: CH. Karnchang Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 68.8 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 17.05 |
| intrinsic value | 59.63 |
| FCF yield | 27.98% |
| P/E | 10.0 |
| ROE | 11.82% |
| ROIC | 1.85% |
| net debt/EBITDA | 14.7 |
| interest coverage | 0.8 |
| insider % | 37.13% |
| div yield | 2.35% |
| payout | 26.39% |
| subscores | profitability=13.0 / earnings_consistency=15.0 / balance_sheet=4.4 / moat_proxies=7.7 / owner_alignment=10.0 / valuation_mos=18.7 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 9.97% | 1/P-E (run-2) |
| FCF yield | 27.98% | run-2 |
| P/B | — | — |
| P/E (ttm) | 10.0 | run-2 |
| div yield (ttm) | 2.35% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 68% of range (lo 10.91 / hi 19.99, last 17.05) | bars |
| 6m momentum (adj) | -4.82% | bars |
| vs sma200 | below | bars |
| mkt cap | 28.65B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[x] watch`  `[ ] reject`
- Size / entry plan: paper-track only — no position
- What would change my mind: same trigger as SYNTEC — property/construction
  order books improving at peers (AMATA, CPN, QH, STECON) AND interest
  coverage back above 1.0 for two quarters. The leverage is the thing to
  watch, not the headline P/E. (CK is infrastructure-heavy — MRT/airports —
  so government capex cycle matters as much as the property cycle.)



- UPDATE 2026-12-14 (OPS-2446 industry-linkage backtest, 483 pairs): the
  original 'developers bloom -> construction follows' framing was tested
  and is DEAD at group level — property_dev->construction partial-corr
  ~0.01, the groups co-move (0.75) rather than sequence. Corrected lead
  order per data: banks' credit growth -> property developers (pc +0.23),
  construction materials/media -> developers (pc +0.18-0.20); contractors
  move WITH the cycle, not after it. Revised watch triggers: (a) Thai
  bank credit growth re-accelerating, (b) cement/steel/materials
  order-book momentum, (c) property transactions/presales recovering.
- Name-specific note: CK keeps its own extra condition (interest coverage >1.0 two quarters) and the govt-capex caveat — MRT/airport work follows the state budget cycle, which the linkage test did not cover.

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
