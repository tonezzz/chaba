# VI SET filing-date PIT audit — 2026-12-29

Card `vi-set-pit-fundamentals` (OPS-3299). Re-scores the TH
vi-score.py universe at 2024-2025 quarter-ends with fundamentals
gated on TRUE SET filing dates (parsed filing-zip timestamps +
SET factsheet API download URLs) instead of Yahoo period-end
keying or the assumed 150d lag. Scorer: vi-score.py v1,
unmodified. Price/quoteSummary snapshot fields held fixed
(fundamentals-availability channel only — same convention as
edge-exhaust/vi-score-pit-audit-2026-12-15).

## Measured SET filing lag — annual periods only
(public date - fiscal year end; the scorer consumes annual types)

| Statement group | n | min | median | p90 | max | >90d | >120d |
|---|---|---|---|---|---|---|---|
| balance_sheet | 2831 | 13 | 56 | 61 | 716 | 132 | 118 |
| income_statement | 2835 | 13 | 56 | 60 | 716 | 111 | 96 |
| cash_flow | 2831 | 13 | 56 | 60 | 716 | 102 | 88 |

## Score deltas — naive (asOfDate<=D) minus pit (filed<=D)

| Score date | n | mean Δ | median Δ | mean\|Δ\| | max\|Δ\| | max Δ | mean\|Δrank\| | max\|Δrank\| | gate flips |
|---|---|---|---|---|---|---|---|---|---|
| 2024-03-31 | 87 | +0.43 | +0.00 | 0.78 | 19.11 | +19.11 | 2.64 | 44 | 0 |
| 2024-06-30 | 87 | +0.35 | +0.00 | 0.35 | 19.11 | +19.11 | 1.47 | 33 | 0 |
| 2024-09-30 | 87 | +0.36 | +0.00 | 0.36 | 19.85 | +19.85 | 1.49 | 34 | 0 |
| 2024-12-31 | 87 | +2.30 | +1.63 | 4.88 | 29.59 | +29.59 | 10.14 | 63 | 5 |
| 2025-03-31 | 87 | +0.40 | +0.00 | 0.40 | 14.74 | +14.74 | 0.55 | 12 | 1 |
| 2025-06-30 | 87 | +0.07 | +0.00 | 0.07 | 6.16 | +6.16 | 0.28 | 12 | 0 |
| 2025-09-30 | 87 | +0.10 | +0.00 | 0.10 | 6.16 | +6.16 | 0.51 | 12 | 0 |
| 2025-12-31 | 87 | +2.54 | +1.19 | 3.43 | 23.17 | +23.17 | 6.87 | 52 | 6 |

**Overall:** 696 name-dates; naive-pit mean +0.82, median +0.00, mean|Δ| 1.30, max|Δ| 29.59, max +Δ 29.59; rank mean|Δ| 2.99 (max 63); 12 gate flips.

## Continuity vs the 150d-lag convention

| Score date | naive-lag150 mean Δ | pit-lag150 mean Δ |
|---|---|---|
| 2024-03-31 | +9.42 | +8.98 |
| 2024-06-30 | +0.01 | -0.34 |
| 2024-09-30 | +0.23 | -0.13 |
| 2024-12-31 | +2.40 | +0.10 |
| 2025-03-31 | +2.49 | +2.10 |
| 2025-06-30 | +0.32 | +0.25 |
| 2025-09-30 | +0.03 | -0.07 |
| 2025-12-31 | +2.50 | -0.04 |

Reading: at FY-boundary dates the true-filing arm and the 150d convention agree closely (2024-12-31: naive-pit +2.30 vs naive-lag150 +2.40; 2025-12-31: +2.54 vs +2.50) — the uniform 150d lag was accidentally about right *at year-ends*. Away from boundaries it is ~3x too conservative (median true lag ~54d): at 2024-03-31 lag150 still excludes FY2023 (Dec-31 + 150d = May-30) although nearly every name filed in Feb — the pit arm scores ~9pts higher than lag150 there. True filing dates also capture the late-filer tail a fixed lag cannot (CPAXT FY2023 filed 2024-09-30: naive-pit +19.1 sustained across Q1-Q3; AEONTS's Feb-FY boundary flips a gate at 2025-03-31; AOT's Sep-FY boundary produces +19.9 at 2024-09-30).

## Largest divergences (|naive-pit| >= 0.5)

| Date | Sym | naive | pit | Δ | top component (Δ) |
|---|---|---|---|---|---|
| 2024-12-31 | TFG.BK | 67.3 | 37.7 | +29.6 | profitability (+0.629) |
| 2025-12-31 | STECON.BK | 52.6 | 29.4 | +23.2 | balance_sheet (+0.460) |
| 2024-09-30 | AOT.BK | 55.6 | 35.8 | +19.9 | earnings_consistency (+0.387) |
| 2024-12-31 | AAV.BK | 54.8 | 35.0 | +19.8 | profitability (+0.441) |
| 2025-12-31 | THAI.BK | 74.4 | 54.6 | +19.8 | profitability (+0.450) |
| 2024-12-31 | SPRC.BK | 65.9 | 46.3 | +19.6 | balance_sheet (+0.562) |
| 2024-12-31 | BTG.BK | 57.5 | 38.3 | +19.2 | balance_sheet (+0.484) |
| 2024-03-31 | CPAXT.BK | 54.5 | 35.3 | +19.1 | earnings_consistency (+0.680) |
| 2024-06-30 | CPAXT.BK | 54.5 | 35.3 | +19.1 | earnings_consistency (+0.680) |
| 2025-12-31 | BTG.BK | 74.5 | 57.5 | +16.9 | profitability (+0.375) |
| 2024-12-31 | CPF.BK | 61.6 | 45.0 | +16.6 | valuation (+0.310) |
| 2024-03-31 | AEONTS.BK | 63.8 | 47.9 | +15.9 | earnings_consistency (+0.680) |
| 2024-12-31 | CCET.BK | 58.7 | 43.6 | +15.1 | valuation (+0.308) |
| 2024-12-31 | BA.BK | 63.8 | 48.9 | +14.9 | valuation (+0.306) |
| 2024-12-31 | EA.BK | 42.0 | 56.9 | -14.9 | profitability (-0.541) |

## Per-field lookahead table

| Source | Timestamp used by scorer | True public availability | Lag (d) | Verdict |
|---|---|---|---|---|
| Yahoo fundamentals-timeseries annual* | `asOfDate` = fiscal period end | SET filing publish date (FIN zip timestamp / factsheet API URL): median ~50d, p90 ~55-59d, tail to ~240d+ for late filers | ~20-240 (measured; was assumed 150) | clean live / **exposed under period-end keying** — this audit quantifies the delta |
| Yahoo quoteSummary snapshot (price, PE, PB, div yield, insider/institutional %) | fetch time | now | 0 | clean live / no PIT variant — held fixed across arms here |
| SET xlsx_panel fundamentals | filing zip timestamp | same | 0 (authoritative) | clean — used as the filing-date oracle |
| Universe membership | current top-80 turnover | now | n/a | survivorship caveat (documented in vi-th-pit-book) |

\* per-type gating: IS types <- income_statement filing, BS types <- balance_sheet, CF types (FCF/OCF/capex/D&A) <- cash_flow; missing group -> period's earliest any-group date; no SET row -> endDate+150d fallback.

## Method / reproduction

- Universe: 88 .BK symbols with both caches (vi-score quoteSummary fetched 2026-12-13/23 + vi-backtest timeseries).
- Score dates: 2024-03-31 .. 2025-12-31 quarter-ends.
- Filing map: data/vi-set-pit/filing_map.json built by this script from xlsx_panel + fundamentals_panel + filing_urls_pre2023 (all pulled read-only from tony-dell ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/ — the ~1.1G doc-store is not in the shared data tier; pull the three .jsonl panels + the two cache dirs data/vi-backtest-ts + data/vi-score-fund (tony-dell:~/CascadeProjects/chaba/data/{vi-backtest/timeseries,vi-score/fundamentals}) before running).
- Arms differ ONLY in which annual periods are eligible; values are today's Yahoo snapshot (restatement caveat identical to the US EDGAR audit).
- PIT input path: `vi-score.py --pit-dir data/vi-set-pit/fund` (--emit-store writes the per-symbol records).
