# dispatch outcome — vi-thai-cashflow-fix (attempt 2)

## What changed

- `scripts/vi-fcf-derive.py` (new, ~650 lines): derives pre-financing
  cash flow per consecutive annual BS pair from the SET factsheet api
  harvest (`factsheet_fin_{bs,is,cf}` + `stock_divhist`), for all 88
  scored TH names. Formula:
  `fcf_derived = dCash - dDebt - dEquity_parent + NI_parent` (= OCF+ICF
  under the financing identity; the card's literal "+dividends" variant
  is computed as `fcf_literal` and rejected — median APE 58% vs 31%).
- `docs/reports/vi-fcf-derive-2026-12-29.md`: method, sources, coverage,
  validation stats, 24-name latest-FY table, caveats, repro commands.

## Result

- Coverage: **83/88 = 94.3%** of scored TH names have >=1 derived FCF
  year (acceptance >=80%). 168 year-rows; no-row names: BANPU/GULF
  (api window gaps), THCOM (no harvest); rows-but-null: DIF (fund),
  TLI (insurance, no debt line anywhere).
- Validation vs disclosed SET CF (OCF+ICF): n=163 pairs, median APE
  31%, MAPE(|act|>=5B) 47%, sign agreement 87.1%, Spearman rho 0.71
  non-FI, median est/act 0.85.
- Cache: `set_fcf` field (per-year fcf_derived/fcf_literal/fi flags/
  debt_src/disclosed pre_fin_cf+ocf+icf, latest_fy/latest_fcf/
  latest_pre_fin_cf) written into all 88
  `~/CascadeProjects/chaba/data/vi-score/fundamentals/<SYM>.json` on
  tony-dell. Backup: `fundamentals.bak-20261229-vifcf/`.
- Panel: `~/CascadeProjects/chaba/data/vi-score/set-fcf-derived.jsonl`
  + `.panel.json` sidecar; worktree copy `data/vi-fcf-dev/`.
- Advisory only: no changes to vi-score.py, vi-paper.py, or any scorer.

## How to verify

- `git show --stat HEAD` — script + report.
- Report table vs `data/vi-fcf-dev/set-fcf-derived.jsonl` rows.
- On tony-dell: `python3 -c "import json;print(json.load(open('$HOME/CascadeProjects/chaba/data/vi-score/fundamentals/PTT.BK.json'))['set_fcf']['latest_fy'])"`
- Re-run: repro block at bottom of the report doc.

spec_coverage:
  - item: "derive FCF from BS/IS diffs (delta cash - delta debt - delta equity + dividends = FCF) using SET factsheet data"
    status: done
    note: "scripts/vi-fcf-derive.py; identity form (+NI) adopted over literal after empirical rejection of +dividends — documented in report"
  - item: "validate against disclosed cash-flow statements for >=10 names"
    status: done
    note: "163 year-pairs across 84 symbols vs disclosed OCF+ICF; table in docs/reports/vi-fcf-derive-2026-12-29.md"
  - item: "store derived FCF in the vi-score cache as a new field for future scorer variants"
    status: done
    note: "set_fcf written into all 88 fundamentals/*.json on tony-dell; additive only, backup kept"
  - item: "derived FCF available for >=80% of scored TH universe"
    status: done
    note: "83/88 = 94.3% have >=1 derived year"
  - item: "advisory only — MUST NOT touch vi-score.py gate/selection or live vi-paper.py"
    status: done
    note: "zero scorer/paper diffs; only new script + report committed"

lessons:
  - "Python `{expr}` is a set literal, not grouping — `{x or y}` inside an expression silently builds a set; use parens."
  - "SET factsheet api window is only ~3yr (~5 recent filings per ticker); annual BS pairs cap at ~2-3 per name — deep history needs the Wayback/filing-XLSX lane."
  - "Debt diffs must use ONE source across a pair — SET-native (FI forms) vs Yahoo annualTotalDebt bases differ enough to fabricate -69B deleveraging (TIDLOR)."
  - "The BS-diff FCF identity carries +NI, not +dividends — dividends cancel inside the book-equity delta; validate formula variants against disclosed CF before shipping."
  - "APE/MAPE explode on near-zero denominators — report median APE + MAPE restricted to |actual|>=5B, plus sign agreement and Spearman for ranking quality."
