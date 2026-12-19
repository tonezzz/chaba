# Investor-type flow harvest recon — SET daily history does not exist free; monthly TRS-break bridge harvested

**Date:** 2026-12-19 · **Card:** `lab-investor-type-harvest` (OPS-2752)
**Mode:** recon-then-collect, executed in-session on tony-dell
**Motivation:** two live questions were blocked on daily investor-type flow —
(1) the calendar anomaly's mechanism (Monday weakness is intraday/Thai-session,
`chirp-matched-filter-pilot-2026-12-19.md` Addendum 3) and (2) the foreign-flow
signal's daily-resolution retest (OPS-0128 was monthly-only).

## Verdict up front

- **Daily investor-type history: does not exist publicly.** Re-verified
  2026-12-19 — every free surface is trailing-window only.
- **Monthly investor-type: partially harvestable.** Found and harvested a
  NEW free source — SET's TRS-break comparison page publishes ~22 months of
  monthly buy/sell/net for all 4 investor types in BOTH pre- and
  post-reclassification terms → `set-investor-type-monthly-trs.csv`
  (88 rows, Jan-2025 → Nov-2026 partial).
- **Deep daily history exists but is PAID:** SET Historical Data Request
  Service lists "Trading information by investor type — since 3 Jan 1995"
  (Infoproducts@set.or.th). Spend decision → Tony.

## Source inventory (all probed 2026-12-19)

| Source | Granularity | Depth | Cost | Verdict |
|---|---|---|---|---|
| `set.or.th/api/.../investor-type-chart` | daily | trailing ~5d only; `?period=1Y`→13 monthly pts; date-range params ignored; 403→Incapsula for non-browser | free | forward-accrual only (collector armed) |
| `set.or.th` investor-type-poptrade-portfolio-swap page | monthly | ~22 months (Jan-2025→Nov-2026), 4 types, dual classification | free | **HARVESTED** (this report) |
| settrade.com investor-type historical report | daily+monthly+YTD | trailing windows only (~1y chart) | free | no added depth |
| Wayback Machine | scattered captures | 11 JSON snapshots 2022-05→2023-03 → 29 net rows | free | too sparse; archive.org was OFFLINE at probe time |
| SET Historical Data Request | daily | **since 1995-01-03** | paid (quote needed) | the real answer for history |
| SET SMART Marketplace API | daily+derivatives | subscription | paid | same data class, API form |
| `set-foreign-trade.csv` (existing) | monthly | 1995-01→2026-11, foreign buy/sell aggregate only | have it | already in studies |

## What was harvested

`experiments/gold-thb-usd-causality/data/set-investor-type-monthly-trs.csv`
(gitignored data tier, consistent with sibling series):

- 88 rows = 22 months × 4 investor types
- Columns: `month, coverage, investor_type, pre_trs_{buy,sell,net}_mb,
  post_trs_{buy,sell,net}_mb` (million baht)
- Investor types: brokerage (บัญชีบริษัทหลักทรัพย์), foreign
  (นักลงทุนต่างประเทศ), domestic_inst (สถาบันในประเทศ),
  domestic_retail (นักลงทุนในประเทศ)
- `coverage=partial` flags 2026-11 (month-to-date 1–13 only)
- Cross-verified against the independent search-render of the same page:
  Oct-2026 foreign pre-TrS net −6,597.33 and Sep-2026 −26,258.77 match.

**Why this matters:** the 2025-11-16 TRS reclassification moved
Total-Return-Swap flow out of "foreign" into "brokerage accounts" —
pre/post series are not comparable naively. This page publishes BOTH
classifications, so the post-break series can be spliced onto pre-break
history with a consistent definition. Domestic inst/retail are identical
pre/post (only foreign↔brokerage moved) — sanity check passed.

## Answers to the two blocking questions

1. **Calendar mechanism (Monday intraday selling):** still needs DAILY
   flow — monthly can't resolve day-of-week. Only paths: forward
   accrual (collector running) or the paid SET history product.
2. **Flow signal daily retest:** same — monthly TRS bridge improves the
   *monthly* flow features (4-type split vs foreign-only, consistent
   definitions across the break) but cannot substitute for daily.

## Recommended next steps

- **FREE (done):** splice `set-investor-type-monthly-trs.csv` into the
  flow-study feature pipeline — upgrades monthly foreign-flow features
  from foreign-only aggregate to 4-type net with break-consistent defs.
- **FREE:** keep the forward daily collector running — ~3-6mo to a usable
  daily sample; add a monthly harvest of this page to it (same playwright
  pattern, page is Incapsula-protected for plain HTTP clients).
- **PAID DECISION (Tony):** SET Historical Data Request "trading
  information by investor type since 1995" — if priced reasonably this
  unlocks the entire daily-flow research lane (calendar mechanism,
  flow×return event studies, OPS-0128 daily retest). Worth an email
  inquiry to infoproducts@set.or.th before deciding — pricing is
  quote-based.

## Caveats

- Table parsed from a web-rendered text capture; cell-wrapping was
  handled positionally (4 type-rows per month in fixed order). Verified
  against an independent render for 2 months; treat as high-confidence
  but spot-check before heavy use.
- A durable collector for this page needs the playwright+chrome path
  (plain curl hits Incapsula) — documented, not built (monthly cadence
  makes manual refresh acceptable for now).
