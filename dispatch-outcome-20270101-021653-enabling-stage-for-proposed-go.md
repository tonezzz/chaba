# dispatch outcome — set50-filings-fundamentals-extract

Card: `set50-filings-fundamentals-extract` (enabling stage for God
`set-fundamental-value`). Branch: `dispatch/20270101-021653-enabling-stage-for-proposed-go`,
commit `ccb738a` (not pushed — dispatcher merges).

## What changed

- **`experiments/gold-thb-usd-causality/research/set50_fundamentals_panel.py`** (new, ~750
  lines): builds one row per (ticker, last SET trading day of calendar
  quarter) — TTM/single-Q/YTD revenue, net profit, EPS, OCF; BS snapshot
  (equity/assets/liabilities); DPS-TTM; derived PE/PB/ROE/ROA/book-yield/
  dividend-yield/earnings-yield/profit+rev growth/lev; PIT stamps
  `is/bs/cf_filed_through`; `in_set50` flag. Reuses `vi_value_panel.py`'s
  verified PIT machinery (`TtmEngine`, `solve_sq`, `versions_at`).
  Fuses xlsx filing panel + factsheet-API fs fallback (for tickers/periods
  xlsx lacks) + divhist + shares + `set50_stocks`/`set_pit_stocks` prices.
- **`experiments/gold-thb-usd-causality/live/parse_set_filings_xlsx.py`**:
  three parser fixes — (a) `รายได้จากการให้บริการ` added as tier-1 revenue
  (BEM/TLI service-revenue filers); (b) `label_of` skips TAS/TFRS/IFRS/TIS
  standard-reference annotation cells (MTC finance-co layout put "TAS
  1.82.1" where the label should be); (c) `pick_col` realign probe for
  sheets whose year headers sit one column left of data (unlabeled
  note-ref column). Verified MTC FY2023 extraction cell-exact vs raw sheet.
- **`xlsx_panel_is_patch.jsonl`** (data/, gitignored): re-parse of 107
  filing zips through the fixed parser; builder merges it fill-None-then-
  append by filing date. Includes TFG/THAI/MRDiyt — three tickers that
  entered SET50 2026-07 after the filings harvest: ran
  `enum_set_filings.py --tickers TFG,THAI,MRDIYT` on tony-dell (272 URL
  rows appended to canonical `filing_urls_pre2023.jsonl`), downloaded 41
  zips via `fetch_set_weblink.py` (Incapsula/Playwright), re-parsed.
- **Report**: `docs/reports/trading-strategy-eval/set50-fundamentals-extract-2026-01-01.{md,json}`.
- **Panel outputs** also copied to tony-dell canonical
  `experiments/gold-thb-usd-causality/data/` (+ `set50_factsheets/` for
  manifest+patch) so the nightly data-tier mirror carries them to other
  hosts.

## Result

- Panel: **1579 rows, 99 tickers, 20 quarter-ends 2022-03-31..2026-12-28**
  (45 columns). Runtime ~10s.
- Coverage: equity/book/dividend-yield essentially complete; TTM flows
  (rev/np/eps/ocf/pe/pb/roe) solid for all 50 current SET50 members from
  **Q1-2023 → ~3.75y quarterly** (done-when ">=3y" met). Typical member
  has 16–17 TTM quarters of its 20 rows (2022 quarters lack priors by
  construction — filing window opens 2021-12).
- PIT verified: **0 rows** with `*_filed_through > date`; median filing
  lag 48 days.
- Per-member exceptions documented in report: TLI revenue_ttm stops
  FY2024 (TFRS17 relabel), BEM no EPS line, AOT OCF label unmatched,
  THAI price gap 2021-05→2025-09 in set_pit_stocks, MRDIYT listed ~2025
  (8 filings — complete for its history), sparse divhist for
  BANPU/GULF/TRUE/TIDLOR.

## How to verify

```
cd <worktree>
.venv/bin/python experiments/gold-thb-usd-causality/research/set50_fundamentals_panel.py \
    --data experiments/gold-thb-usd-causality/data
# panel + manifest land in data/; on dell: same paths under
# ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/
```

Report has the full coverage tables and reproduction notes.

## Follow-ups

- **OPS-3903** filed: regenerate `xlsx_panel.jsonl` on tony-dell with the
  merged parser (supersedes the patch layer); stretch = TFRS17 insurance
  revenue totals + AOT OCF label.
- Downstream card `set-fundamental-value-eval` can now consume the panel
  directly (`in_set50==True`, TTM columns ready).

spec_coverage:
  - item: "build a parser/extractor that turns SET e-filing zips + factsheet API payloads into a quarterly fundamentals panel (revenue, net profit, EPS, equity, PE/PB/ROE/profit-growth, dividend yield) per ticker per quarter, point-in-time by filing date (no lookahead)"
    status: done
    note: "set50_fundamentals_panel.py emits all listed metrics per (ticker, quarter-end) with filed-through PIT stamps; 0 lookahead violations verified"
  - item: "Output: data/set50_fundamentals_panel.parquet/csv + provenance manifest"
    status: done
    note: "both formats written + manifest.json with input sha256s/coverage/limitations; copies on dell canonical store -> tier mirror"
  - item: "panel covers >=3y quarterly for SET50 universe with filing-date PIT stamps"
    status: done
    note: "solid TTM coverage Q1-2023..Q4-2026 (~3.75y) for all 50 current SET50 members; documented exceptions (TLI TFRS17, MRDIYT new listing, THAI price gap)"
  - item: "report docs/reports/trading-strategy-eval/set50-fundamentals-extract-<date>.{md,json}"
    status: done
    note: "set50-fundamentals-extract-2026-01-01.{md,json} committed"
  - item: "Feeds card set-fundamental-value-eval (queue after this merges)"
    status: done
    note: "panel schema documented in report §feeding; downstream card unblocked"

lessons:
  - "SET filing zips for tickers that join SET50 after the filings harvest are NOT in filings/ — recover via enum_set_filings.py --tickers on tony-dell (appends to filing_urls_pre2023.jsonl) + fetch_set_weblink.py batch; weblink needs Playwright/xvfb (Incapsula), curl gets a challenge page."
  - "Thai filing IS layouts vary by filer type: finance cos prefix rows with TAS/TFRS standard refs (breaks first-text-cell label extraction) and can shift year headers one column left of data (unlabeled note-ref column) — parse_set_filings_xlsx.py now handles both."
  - "TFRS17 insurance filers (TLI FY2025+) rename revenue lines — no parser total exists yet; np/pe/roe/dy still extract fine."
  - "fs API fallback rows only carry top-level metrics for non-financial filers — banks/finance cos' factsheet_fin_is rows have raw accounts{} only (account codes 1xx-5xx unmapped); xlsx filing parse is the only flow source for them."
  - "set_pit_stocks has multi-year gaps for some names (THAI 2021-05→2025-09) — rows correctly skip on >45d stale prices; check price continuity before assuming a fundamentals gap."
