---
sym: SYNTEC.BK
date: 2026-12-13
verdict: "watch"
verdict_date: 2026-12-14
watch_peers: [AMATA.BK, CPN.BK, QH.BK, SIRI.BK, WHA.BK, STECON.BK, CK.BK]
generated_by: scripts/vi-assess.py
---

# VI assessment — SYNTEC.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.

## 1. BUSINESS

- Sector: Industrials (scorecard)
- Industry: Engineering & Construction
- Region guess: TH
- Business: Syntec Construction Public Company Limited, together with its subsidiaries, provides construction contracting and real estate development services in Thailand. It operates in four segments: Construction Business; Real Estate Development for Room Service or Service Apartment and Rental Business; Operate the Management Business for Hotel, Service Apartment, and Other Properties; and Provide...
- Name: Syntec Construction Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 80.3 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 1.73 |
| intrinsic value | 4.40 |
| FCF yield | 20.34% |
| P/E | 4.3 |
| ROE | 9.81% |
| ROIC | 8.72% |
| net debt/EBITDA | 0.9 |
| interest coverage | 15.7 |
| insider % | 58.33% |
| div yield | 6.94% |
| payout | 30.02% |
| subscores | profitability=13.5 / earnings_consistency=12.0 / balance_sheet=20.0 / moat_proxies=4.8 / owner_alignment=10.0 / valuation_mos=20.0 |
| data gaps | no gross margin |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 23.12% | 1/P-E (run-2) |
| FCF yield | 20.34% | run-2 |
| P/B | — | — |
| P/E (ttm) | 4.3 | run-2 |
| div yield (ttm) | 6.94% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 49% of range (lo 1.50 / hi 1.97, last 1.73) | bars |
| 6m momentum (adj) | 7.71% | bars |
| vs sma200 | above | bars |
| mkt cap | 2.73B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  **[x] watch**  `[ ] reject`
- Size / entry plan: n/a (watch — no position)
- What would change my mind: I'd buy if related businesses are blooming so we can expect them to follow — i.e. property/construction/hotel end-markets turning up first (order book leads earnings). Also need: 2 more quarters of steady profits + receivables stabilizing (wc_drift flag). Reject if real-money size needs larger caps. (Tony verdict 2026-12-14 — agreed with Devin suggestion, refined the trigger to a sector read-across.)
- What would change my mind:



- UPDATE 2026-12-14 (OPS-2446 industry-linkage backtest, 483 pairs): the
  original 'developers bloom -> construction follows' framing was tested
  and is DEAD at group level — property_dev->construction partial-corr
  ~0.01, the groups co-move (0.75) rather than sequence. Corrected lead
  order per data: banks' credit growth -> property developers (pc +0.23),
  construction materials/media -> developers (pc +0.18-0.20); contractors
  move WITH the cycle, not after it. Revised watch triggers: (a) Thai
  bank credit growth re-accelerating, (b) cement/steel/materials
  order-book momentum, (c) property transactions/presales recovering.
- Name-specific note: For SYNTEC specifically: its earnings are coincident with the cycle, not lagging it — the real upstream tells are bank credit and materials orders. Keep the original extra conditions (2 quarters steady profits, receivables stabilizing).

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
