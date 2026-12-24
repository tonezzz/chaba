# Dispatch outcome — vi-value-investor (phase-0 children)

## What changed

- `experiments/gold-thb-usd-causality/research/vi_value_panel.py` (new, ~640 lines):
  point-in-time fundamentals+valuation panel for SET50. One JSONL row per
  ticker × month-end (2,960 rows, 51 tickers, 2022-01..2026-11). Joins
  daily close, paidupCapital/par shares, TTM income/cash-flow solved from
  audited filing XLSX (`xlsx_panel.jsonl`) gated by SET disclosure dates
  (`filing_urls_pre2023.jsonl`), latest balance sheet, and DPS-TTM from
  `stock_divhist`. Emits pe/ey/pb/book_yield/bvps/dy/roe_ttm/roa_ttm/
  lev_*/ocf_to_ni/rev_growth_yoy.
- `experiments/gold-thb-usd-causality/research/vi_screen_backtest.py` (new):
  five cross-sectional-percentile VI screens + equal-weight control,
  month-end rebalance, 0.15% turnover cost, vs SET50 index and
  equal-weight universe.
- `docs/reports/2026-12-13-vi-value-panel-set50.md` — full writeup.
- `docs/ssot/jobs/experiments/2026-12-13-vi-value-panel-set50.yml` — trail.
- Commit `6deaffed6b6` on `dispatch/20261213-141105-phase-0-this-card-s-children-a`.
  Data artifacts (panel/validation/backtest JSON, ~2MB total) are
  gitignored; synced to tony-dell exec checkout
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/`.

## Key findings

- Thai filing period labels are NOT self-describing: `Q9<y>` is both the
  SET-API annual convention AND the parser's n==0 fallback, so coverage
  must be inferred per obs (endmonth + revenue-plausibility disambiguation,
  `resolve_coverage`). IS obs mix single-quarter (Q1-Q4), YTD (6M/9M) and
  FY (Q9@Dec) within one FY — e.g. AOT files Q1/Q2/Q4 singles but its
  Sep obs is 9M-YTD.
- Validation vs Wayback official ratios: PE med|err| 8.9% (n=142),
  PB 6.0% (n=156), DY 3.8% (n=139).
- Backtest 2023-02..2026-11 (SET50 flat +0.3%): `cheap_triple`
  (ey≥p66 & pb≤p34 & dy≥p66) +50.2% tot, Sharpe 0.83, maxDD -14.8%;
  `div_cash` (dy≥p66 & dy≥3% & ocf_to_ni≥0.8) +42.3%, Sharpe 0.75.
  `cheap_book` alone = value trap (-0.4%). Edge concentrated in 2025 —
  regime vs edge unresolved; longer window needed.
- CCET filings mix consolidated/separate scopes (FY rev ~4B vs 9M ~110B)
  — flagged data-quality outlier, exclude pending parser fix.

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/vi_value_panel.py --from 2022-01-01 --validate
python3 research/vi_screen_backtest.py --json /tmp/bt.json
```

(Needs pandas — tony-dell exec `.venv/bin/python`, or a local venv.)
Expect PE med err ~9%, cheap_triple ~+50% vs SET50 ~+0.3% over the window.

## Caveats carried forward

Survivorship (current 51 constituents only — set-pit-constituents is
backlog), ~3.8y single-regime window, shares held constant (no
corporate-action adjustment), filing coverage caps TTM at ~mid-2023.

lessons:
- Thai SET filing `period` labels lie: `Q9<y>` = annual convention OR parser n==0 fallback; `Q3<y>` can be a 3-month single while `9M<y>` is YTD — never trust the label alone, key obs by (endDate, coverage) and disambiguate ambiguous obs by value-consistency within the FY.
- `is_end[4:]` on "YYYY-MM-DD" keeps the leading dash → "2025--09-30" silently breaks downstream date math; slice `[5:]` or use `isocalendar`-style parsing.
- Screen-name collisions with panel field names (`book_yield`) silently produce DataFrame-vs-Series `&` errors in pandas groupby code — prefix screen columns.
- Benchmark windows must share the same `--to` clip: bench data extends past panel end (2026-12-11 vs 2026-11-30) and silently inflates/deflates comparison returns.
- ssh alias on idc02 dispatch hosts is `tony-dell` (not `tony-dell-m2m`); the exec checkout's `.venv/bin/python` has pandas — worktree python3 may not.
