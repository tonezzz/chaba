---
sym: QH.BK
date: 2026-12-13
verdict: "watch"
generated_by: scripts/vi-assess.py
---

# VI assessment — QH.BK

Draft generated 2026-12-13 from committed caches/reports. Blocks 1-4 machine-filled; block 5 is the human call. Advisory only — nothing here feeds vi-score.py or vi-paper.py.
**Sector triage**: `Real Estate` is a historically INVERTED sector (vi-sector-decay spearman<0) — the machine score anti-predicts there. Extra skepticism warranted; weight the forensic block heavier than usual.

## 1. BUSINESS

- Sector: Real Estate (scorecard)  ⚠ inverted
- Industry: Real Estate - Development
- Region guess: TH
- Business: Quality Houses Public Company Limited, together with its subsidiaries, engages in the property development business in Thailand. The company operates through four segments: Real Estate Business, Hotel Business, Rental Business, and Others. It develops and sells land and houses and residential condominium units; rents office buildings; and provides services for residential buildings, as well as...
- Name: Quality Houses Public Company Limited

## 2. SCORECARD

Source: `run-2` scorecard (`2026-12-12-vi-score-phase0-run2.json`, 2026-12-12)

| field | value |
|---|---|
| score | 72.4 |
| gate | True (run-2 scorecard) |
| mos_flag | True |
| price | 1.37 |
| intrinsic value | 4.28 |
| FCF yield | 24.99% |
| P/E | 8.1 |
| ROE | 5.71% |
| ROIC | 0.54% |
| net debt/EBITDA | 12.9 |
| interest coverage | 1.4 |
| insider % | 38.41% |
| div yield | 6.57% |
| payout | 53.89% |
| subscores | profitability=9.3 / earnings_consistency=15.0 / balance_sheet=8.7 / moat_proxies=10.2 / owner_alignment=10.0 / valuation_mos=19.2 |

## 3. FORENSIC FLAGS

- Not in the vi-flags universe (TH top-80 turnover) or flags report predates this name.
- Backtest (2026-12-13): names with worst-severity 'none' showed fwd-12m excess -14.09% vs benchmark (n=638, hit 38%). Flags mean 'read the statements', not 'avoid'.

## 4. CONFIRM / DENY (auto-metrics)

| metric | value | source |
|---|---|---|
| earnings yield | 12.41% | 1/P-E (run-2) |
| FCF yield | 24.99% | run-2 |
| P/B | — | — |
| P/E (ttm) | 8.1 | run-2 |
| div yield (ttm) | 6.57% | run-2 |
| div coverage (FCF/div) | — | — |
| vs 52w range | 70% of range (lo 1.18 / hi 1.45, last 1.37) | bars |
| 6m momentum (adj) | 5.26% | bars |
| vs sma200 | above | bars |
| mkt cap | 14.53B THB | yahoo meta |

Human reads: does cheapness (EY/FCF/PB vs own history) survive the flags? Does the dividend look funded by FCF or by hope?

## 5. VERDICT (human)

- Decision: `[ ] buy`  `[x] watch`  `[ ] reject`
- Size / entry plan: paper-track only — no position
- What would change my mind: property presales/transactions recovering
  at Thai developers broadly (this IS a SYNTEC trigger name) AND dividend
  staying funded through the cycle. Inverted-sector score means the
  cheapness read is trusted least here.



- UPDATE 2026-12-14 (OPS-2446 industry-linkage backtest, 483 pairs): the
  original 'developers bloom -> construction follows' framing was tested
  and is DEAD at group level — property_dev->construction partial-corr
  ~0.01, the groups co-move (0.75) rather than sequence. Corrected lead
  order per data: banks' credit growth -> property developers (pc +0.23),
  construction materials/media -> developers (pc +0.18-0.20); contractors
  move WITH the cycle, not after it. Revised watch triggers: (a) Thai
  bank credit growth re-accelerating, (b) cement/steel/materials
  order-book momentum, (c) property transactions/presales recovering.
- Name-specific note: QH sits mid-chain: preceded by materials/media, followed by banks. Its own presales/transactions are the DOWNSTREAM confirmation, not the lead signal — watch materials orders + bank credit first.

<!-- fill `verdict:` in the front-matter too — the aggregator reads it for the verdict-vs-returns calibration (same method as vi-flags-backtest) -->
