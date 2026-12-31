# SET50 quarterly fundamentals panel — filings → PIT panel (card set50-filings-fundamentals-extract)

Date: 2026-01-01 · Worktree: `dispatch-wt-20270101-021653-enabling-stage-for-proposed-go`
Enables: God `set-fundamental-value` (vi-quality-value analogue for SET) via card `set-fundamental-value-eval`.

## Deliverables

| artifact | location |
|---|---|
| Panel (csv + parquet) | `experiments/gold-thb-usd-causality/data/set50_fundamentals_panel.{csv,parquet}` — **1579 rows × ~60 cols, 99 tickers, 20 quarter-ends 2022-03-31..2026-12-28** |
| Provenance manifest | `experiments/gold-thb-usd-causality/data/set50_factsheets/set50_fundamentals_panel.manifest.json` (input sha256s, row counts, coverage, limitations) |
| Panel builder | `experiments/gold-thb-usd-causality/research/set50_fundamentals_panel.py` (reuses `vi_value_panel.py` PIT engine: `TtmEngine`, `solve_sq`, `versions_at`, `latest_bs`) |
| Parser fixes | `experiments/gold-thb-usd-causality/live/parse_set_filings_xlsx.py` (service-revenue label, TAS-standard-ref skip, shifted-column realign) |
| Re-parse patch | `data/set50_factsheets/xlsx_panel_is_patch.jsonl` + `filings_reparse/` zips (107 zips) |

`data/` is gitignored — the panel lives in the experiment data dir of this
worktree; regenerate with:

```
.venv/bin/python experiments/gold-thb-usd-causality/research/set50_fundamentals_panel.py \
    --data experiments/gold-thb-usd-causality/data
```

## Row semantics

One row per `(ticker, last SET trading day of calendar quarter)`. All
fundamentals are **point-in-time**: only filing versions with
`filing_date <= snapshot date` are visible (`versions_at`); no lookahead.
PIT stamps: `is_filed_through` / `bs_filed_through` / `cf_filed_through`
= newest filing date incorporated per statement. Verified: **0 rows**
where a filed-through stamp exceeds the snapshot date; median filing
lag ~48 days (Thai quarterly reporting cadence).

Key columns: `revenue_ttm`, `net_profit_ttm`, `eps_ttm`, `ocf_ttm`
(Thai-YTD TTM solve via `solve_sq`), `equity_parent`, `total_assets`,
`total_liabilities`, single-quarter `*_q`, YTD `*_ytd` + `*_growth_ytd_yoy`,
`dps_ttm`, derived `pe`/`pb`/`roe_ttm`/`roa_ttm`/`book_yield`/
`dividend_yield`/`earnings_yield`/`profit_growth_yoy`/`rev_growth_yoy`/
`lev_*`, `in_set50` (from `set_constituents_pit.csv`).

## Sources fused

1. **`xlsx_panel.jsonl`** (audited filing-zip IS/BS/CF, 3889 rows /
   58 tickers / 1360 zips) — authoritative statements.
2. **`xlsx_panel_is_patch.jsonl`** (NEW, 318 rows) — re-parse of 107
   filing zips with the fixed parser; merges as fill-None-then-append
   versions keyed by filing date. Recovered: BEM service-revenue (16
   TTM quarters), MTC finance-co layout (was 1 IS row → 19, full TTM),
   TLI revenue for pre-TFRS17 periods, QTCG; plus TFG/THAI/MRDiyt
   zips backfilled from SET weblink (see below).
3. **`fundamentals_panel.jsonl` fs fallback** — `factsheet_fin_{is,bs,cf}`
   API rows fill (ticker, period, coverage) keys xlsx lacks; covers
   former SET50 members and post-harvest listings (YTD view only —
   API window ~5 filings can't TTM-solve).
4. **Dividends** (`stock_divhist`), **shares** (`paidupCapital/par`),
   **prices** (`set50_stocks` + `set_pit_stocks` fallback, 235 extra
   names), **membership** (`set_constituents_pit.csv`).

## Coverage (SET50-member rows, n=924 across 59 tickers)

Per-quarter, members with TTM flows (`rev`/`np`/`pe`) vs members present:

| quarter | members | rev_ttm | eq | pe | dy |
|---|---|---|---|---|---|
| 2022 Q1–Q3 | 40–42 | 0–4 | all | 0–4 | 18–35 |
| 2023 Q1–Q4 | 42–44 | 41–43 | all | 41–43 | 36–40 |
| 2024 | 48–49 | 44 | ~all | 44 | 44–45 |
| 2025 | 48–50 | 45–49 | all | 45–50 | 44–47 |
| 2026 | 49–50 | 47–49 | all | 47–50 | 47–50 |

- **TTM fundamentals solid from Q1-2023 → ~3.75y quarterly** (done-when
  ">=3y" met). 2022 rows carry equity/book/dividend-yield only — the
  filing window opens 2021-12 so TTM priors don't exist yet.
- **All 50 current SET50 members** have TTM rev/np/pe on their member
  quarters: typical 16–17 of 20 rows (first 4 quarters of 2022 lack
  priors by construction); exceptions below.
- Former SET50 members (pre-2022 exit) appear with fs-fallback YTD
  coverage only — their filings predate the harvest window.

### Current-member exceptions (honest gaps)

| ticker | gap | reason |
|---|---|---|
| TLI | `revenue_ttm` stops FY2024 (np/pe/roe/dy continue) | TFRS17 insurance format from FY2025 — revenue lines renamed, parser doesn't total them |
| BEM | `eps_ttm` absent | filings carry no EPS line (pe uses net profit — unaffected) |
| SCB, TFG | rev_ttm on 12/15–20 rows | later listings / shorter filing history in window |
| THAI | 6 rows only | price series in `set_pit_stocks` has a gap 2021-05→2025-09 (rows emit only where price fresh ≤45d); fundamentals themselves complete back to 2023 |
| MRDIYT | 4 TTM quarters | listed ~2025 — only 8 filings exist; coverage is complete for its history |
| AOT | `ocf_ttm` absent | CF statement label not matched by `p_ocf` |
| BANPU/GULF/TRUE/TIDLOR | `dividend_yield` sparse | divhist API window gaps, not a parse failure |

## Parser fixes made this session (`parse_set_filings_xlsx.py`)

1. **Service-revenue predicate** — added `รายได้จากการให้บริการ` (tier-1
   generic revenue) for concession/infra filers (BEM, TLI).
2. **TAS/TFRS standard-reference skip** — `label_of` now skips
   `TAS 1.82.1`-style annotation cells that precede real labels
   (finance-company IS layout, MTC).
3. **Shifted-column realign** — `pick_col` probes data density: when a
   year header sits one column left of the data (unlabeled note-ref
   column, MTC layout), shifts right. Conservative: only when the
   header column holds zero values ≥1000 and the next holds ≥5.

Verified MTC FY2023 extraction against the raw sheet: total revenue
24,526,176,334 / NP 4,906,468,019 / EPS 2.3144 — exact match,
consolidated column.

## New-member filing backfill

TFG, THAI, MRDIYT entered SET50 2026-07 — after the filings harvest.
Ran `enum_set_filings.py --tickers TFG,THAI,MRDIYT` on tony-dell (SET
news API, ~5y window) → 272 URL rows appended to
`filing_urls_pre2023.jsonl` (canonical index enriched); downloaded
41 zips via `fetch_set_weblink.py` (Incapsula/Playwright) → re-parsed
→ TFG 17, THAI 16, MRDIYT 8 IS rows with full quarterly singles +
YTD. MRDIYT genuinely has only ~8 filings (recent listing).

## Known limitations / follow-ups

- `xlsx_panel.jsonl` on the exec checkout predates the parser fixes —
  the patch file carries the delta. **Follow-up:** regenerate
  `xlsx_panel.jsonl` on tony-dell with the fixed parser (supersedes
  the patch; also benefits any future re-parse).
- TFRS17 insurance revenue aggregation (TLI and future insurance
  filers) needs a dedicated total-revenue rule.
- AOT OCF label; BEM EPS absence — single-ticker label gaps.
- fs-fallback tickers are YTD-only by construction (API ~5-filing
  window); deep history needs the Wayback lane (existing card
  `set-fundamentals-pre2023-backfill` covers the mechanism).
- Shares constant per ticker (paidupCapital/par, latest) — PB
  approximate for serial issuers (same caveat as vi_value_panel).

## Verification

```
# rebuild + coverage
.venv/bin/python experiments/gold-thb-usd-causality/research/set50_fundamentals_panel.py \
    --data experiments/gold-thb-usd-causality/data
# spot-check PIT: no is_filed_through > date
python - <<'EOF'
import pandas as pd
df = pd.read_parquet('experiments/gold-thb-usd-causality/data/set50_fundamentals_panel.parquet')
assert not (pd.to_datetime(df.is_filed_through) > pd.to_datetime(df.date)).any()
EOF
```

Feeding `set-fundamental-value-eval`: filter `in_set50==True`, use
`revenue_ttm`/`net_profit_ttm`/`eps_ttm`/`pe`/`pb`/`roe_ttm`/
`profit_growth_yoy`/`dividend_yield` directly; `*_filed_through`
stamps allow audit of exactly what was knowable at each snapshot.
