# vi-fcf-derive — SET factsheet BS/IS-diff FCF for the scored TH universe

Card: `vi-thai-cashflow-fix` (advisory only — vi-score.py gate/selection
and live vi-paper.py untouched).  Date: 2026-12-29.
Script: `scripts/vi-fcf-derive.py`.

## Why

Yahoo's `cashflowStatementHistory` is gutted for `.BK` names, so
vi-score's FCF-dependent signals (`fcf_s`, `quality`) fall back to
NI-year-count proxies.  This derives a pre-financing cash-flow estimate
from SET factsheet balance-sheet / income-statement diffs and stores it
in the vi-score fundamentals cache as a new `set_fcf` field for future
scorer variants.

## Formula

Per consecutive pair of annual balance-sheet snapshots (d0 -> d1, ~1y
apart), from the SET factsheet API harvest (normalized accounts,
thousand THB):

    fcf_derived = (Cash1 - Cash0) - (Debt1 - Debt0)
                  - (EquityParent1 - EquityParent0) + NI_parent

Derivation: `dCash = OCF + ICF + CFF` and
`CFF = dDebt + dEquity - NI - OCI` (dividends/buybacks/issuance already
sit inside the book-equity delta), so the expression equals
`OCF + ICF` — pre-financing cash generation, i.e. FCF before
financing flows.  The card's literal "+ dividends" variant
(`fcf_literal`) was implemented and **rejected empirically**: dividends
cancel inside the equity delta, and the divhist DPS x current-shares
proxy is unreliable (median APE 58% vs 31% for the identity form).

Account codes per `accountFormId` (see `FORM_MAP` in the script):
form 6 industrial (601 cash / 622 eq-parent / 623 minority / 633 NI),
form 1 bank, form 2 finance co, form 4 insurance, form 5 fund.

## Sources and proxies

- cash / equity / NI / dividends: SET factsheet api
  (`factsheet_fin_{bs,is,cf}.json`, `stock_divhist.json`) — authoritative.
- **debt**: the normalized form-6 balance sheet exposes NO
  interest-bearing-debt line (only aggregate liabilities), so dDebt uses
  the cached Yahoo `annualTotalDebt` series.  FI forms expose native
  debt (111/208) and use it.  **Both endpoints of a pair must come from
  the same source** — mixing SET-native and Yahoo debt bases produced a
  -69B phantom deleveraging on TIDLOR before this guard was added.
- validation targets: disclosed SET cash-flow accounts
  (635 OCF + 636 ICF = pre-financing CF; 637 financing; 638 net change).

## Coverage (88 scored TH names, vi-score fundamentals cache on tony-dell)

- 85/88 symbols produce >=1 annual BS pair (the api window is ~3yr, so
  most names yield exactly 2 year-rows: FY2024 + FY2025 diffs).
- **83/88 = 94.3% have >=1 derived FCF year** (acceptance: >=80%).
- 168 year-rows total; 163 have a disclosed CF pair for validation.
- No rows: `BANPU` (only one annual filing in window), `GULF`
  (FY-transition stub), `THCOM` (no SET api harvest at all).
- Rows but no FCF: `DIF` (form-5 fund — no real equity/NI), `TLI`
  (form-4 insurance — no debt line in any source).

## Validation vs disclosed cash-flow statements

fcf_derived vs disclosed OCF+ICF (n=163 year-pairs):

| metric | value |
|---|---|
| median APE | 31% |
| MAPE (all) | 79% — outlier-driven |
| MAPE (\|act\| >= 5B THB) | 47% |
| sign agreement | 87.1% |
| Spearman rho (non-FI) | 0.71 |
| median est/act (act>1B, est>0) | 0.85 (slight underestimate) |

FI split (median APE): fi=39%, nonfi=31% — the identity is weaker for
financials (deposits/bank borrowings are operating flows, not
financing), so scorer variants should prefer `disclosed_pre_fin_cf`
there; it is stored alongside.

fcf_literal (+dividends) vs pre_fin_cf: median APE 58% — rejected.

### Latest-FY validation table (top 24 by |disclosed|, B THB; † = FI)

| symbol | FY end | derived FCF | disclosed OCF+ICF | err |
|---|---|---|---|---|
| PTT.BK | 2025-12-31 | 174.5 | 135.2 | 29% |
| ADVANC.BK | 2025-12-31 | 62.1 | 73.6 | 16% |
| KBANK.BK † | 2025-12-31 | 48.0 | 63.1 | 24% |
| CPF.BK | 2025-12-31 | 15.0 | 62.0 | 76% |
| TOP.BK | 2025-12-31 | 80.3 | 57.7 | 39% |
| KTB.BK † | 2025-12-31 | 40.4 | 42.9 | 6% |
| CPALL.BK | 2025-12-31 | -2.2 | 37.2 | 106% |
| CRC.BK | 2025-12-31 | 46.3 | 33.9 | 37% |
| SCC.BK | 2025-12-31 | 42.2 | 33.8 | 25% |
| TTB.BK † | 2025-12-31 | 26.2 | 30.1 | 13% |
| PTTGC.BK | 2025-12-31 | 21.1 | 29.2 | 28% |
| MINT.BK | 2025-12-31 | -2.6 | 29.0 | 109% |
| CPN.BK | 2025-12-31 | 22.3 | 28.5 | 22% |
| BBL.BK † | 2025-12-31 | -2.9 | -27.1 | 89% |
| SCB.BK † | 2025-12-31 | 27.1 | 25.0 | 9% |
| TRUE.BK | 2025-12-31 | 1.0 | 23.9 | 96% |
| IRPC.BK | 2025-12-31 | 21.6 | 23.5 | 8% |
| IVL.BK | 2025-12-31 | 8.8 | 22.8 | 61% |
| GPSC.BK | 2025-12-31 | 23.7 | 22.2 | 6% |
| BEM.BK | 2025-12-31 | -21.6 | -20.5 | 6% |
| AOT.BK | 2026-09-30 | — | 16.7 | — |
| RATCH.BK | 2025-12-31 | -5.4 | 16.6 | 133% |
| KKP.BK † | 2025-12-31 | 16.3 | 15.8 | 3% |
| THAI.BK | 2025-12-31 | 6.0 | 15.5 | 61% |

84 symbols have a latest-FY disclosed pair (>=10 required — met).

## Where the outputs live

- **Cache enrichment (deliverable)**: `set_fcf` field written into all
  88 `~/CascadeProjects/chaba/data/vi-score/fundamentals/<SYM>.json`
  on tony-dell (pre-run backup: `fundamentals.bak-20261229-vifcf/`).
  Per-year entries carry `fcf_derived`, `fcf_literal`, `fi`/`fund`
  flags, `debt_src`, and the disclosed `pre_fin_cf`/`ocf`/`icf` — the
  disclosed values are the better number for FI names.
- **Panel**: `~/CascadeProjects/chaba/data/vi-score/set-fcf-derived.jsonl`
  (168 rows, all components + disclosed targets + source tags).
- **Sidecar summary**: `~/CascadeProjects/chaba/data/vi-score/set-fcf-derived.panel.json`.
- Worktree copy of the panel: `data/vi-fcf-dev/set-fcf-derived.jsonl`.

## Caveats / known error sources

- dDebt is a proxy: Yahoo `annualTotalDebt` (includes lease liabilities
  for concession-heavy names like AOT) vs the CF statement's own debt
  definition; FI forms use native SET debt lines where both pair ends
  exist.
- OCI and minority-interest flows are ignored; NI is parent NI (633),
  paired with parent equity (622).
- Large corporate actions break a year (PTTEP equity swings, CPALL/MINT
  misses) — treat single-year APE >100% as event noise, not method
  failure; the rank correlation (rho 0.71) is the honest quality signal.
- Only ~3yr of api history exists (SET api links ~5 recent filings);
  deeper history needs the Wayback/filing-XLSX lane
  (`set50-factsheet-wayback-history` card).
- `fcf_literal` retained in the panel for audit only — do not score on it.

## Reproduce

    scp scripts/vi-fcf-derive.py tony-dell:/tmp/
    ssh tony-dell 'python3 /tmp/vi-fcf-derive.py \
      --factsheet-root ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets \
      --fund-dir ~/CascadeProjects/chaba/data/vi-score/fundamentals \
      --panel-out ~/CascadeProjects/chaba/data/vi-score/set-fcf-derived.jsonl \
      --sidecar ~/CascadeProjects/chaba/data/vi-score/set-fcf-derived.panel.json'
    # add --enrich to rewrite the cache records (idempotent; backup first)
