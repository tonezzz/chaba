# VI moat proxies — v1 flat-pillar post-mortem, v2 proxy spec, FCF lineage

Card: `vi-moat-proxy-replace` (OPS-3301). Date: 2026-12-30.
Code: `scripts/vi-score.py` (`--scorer v2`), `scripts/vi-paper.py`
(shadow reporting). Advisory only — live v1 untouched.

## Why v1 moat was flat 0.33 for every name

v1's moat leg needs `revenue` to build `capex_rev`, `rd_rev` and
`has_rd`. v1 resolves revenue only from the quoteSummary
`incomeStatementHistory` module — which Yahoo gutted — and deliberately
does NOT read `annualOperatingRevenue` from the timeseries endpoint
(added to `TS_TYPES` for v2 only, so live v1 scores stay
byte-identical). Result: `revenue=None` -> `capex_rev=None`,
`rd_rev=None`, `has_rd=False`, both margin CVs `None` ->
`moat_s = 0.45*0.3 + 0.30*0.3 + 0.25*0.4 = 0.325` for **every** name.
Verified offline 2026-12-30 (tests/test_vi_score_v2_moat.py): two
synthetic names with opposite fundamentals both score moat=0.325
under v1.

## v2 moat proxy spec (already coded, card ...-b1266f)

`moat_proxies = min(0.40*stab_m + 0.30*capex_term + 0.30*rd_term, 1)`

| leg | weight | input | transform |
|---|---|---|---|
| margin stability `stab_m` | 0.40 | `op_margin_cv_ts`, `gp_margin_cv_ts` — pstdev/mean of (OperatingIncome|GrossProfit)/OperatingRevenue over last <=5 FYs from timeseries (quoteSummary incomeStatementHistory fallback) | each `1/(1+cv)`, missing -> 0.3; mean of the two |
| asset-light `capex_term` | 0.30 | `capex_rev = |annualCapitalExpenditure| / annualOperatingRevenue` (latest FY; capex is negative-signed, magnitude used) | 1.0 if <5%; else `sat((0.15-x)/0.10)`; missing -> 0.3 |
| R&D intensity `rd_term` | 0.30 | `rd_rev = annualResearchAndDevelopment / revenue` (latest FY) | `sat(rd_rev, 0.15)`; missing -> 0.4 if `has_rd` (rd/rev>2%) else 0.2 |

Deliberately EXCLUDED (backtest showed both anti-predict 12m returns):
`intangibles_assets`, `nppe_assets` — collected as dossier fields only.

v2 revenue resolution: `annualTotalRevenue` -> `annualOperatingRevenue`
(timeseries) -> gutted incomeStatementHistory fallback. v1 stops at
the gutted module, preserving live scores.

Offline verification (synthetic records, this dispatch): stable-margin
asset-light R&D-heavy name moat=0.940 vs volatile capex-heavy no-R&D
name moat=0.296 under v2 — the pillar discriminates; under v1 both
are 0.325.

Live smoke (2026-12-30, `--thai 5 --us 0 --scorer v2 --no-bars`,
top-turnover TH names, real Yahoo timeseries):

| sym | moat v2 | capex/rev | rd/rev | op/gp margin CV | note |
|---|---|---|---|---|---|
| DELTA.BK | 0.659 | 0.076 | 0.030 | 0.064 / 0.065 | all inputs live |
| PTT.BK | 0.661 | 0.065 | — | 0.208 / 0.115 | no R&D reported |
| KBANK.BK | 0.480 | 0.034 | — | — / — | bank: margin CVs unserved |
| GULF.BK | 0.410 | 0.234 | — | 0.131 / 0.154 | capex-heavy developer |
| KTB.BK | 0.465 | 0.055 | — | — / — | bank: margin CVs unserved |

Read: moat spans 0.41–0.66 (vs flat 0.325 v1) on real .BK data;
`capex_rev` and `revenue` populated 5/5 — Yahoo timeseries coverage
is good for the top-turnover names. Two structural flat spots remain
on TH: `rd_rev` is None for 4/5 (Thai filers mostly don't report R&D
through this field -> rd_term sits at the 0.2 default, so the R&D leg
mostly discriminates US names), and margin CVs are unserved for banks
-> stab legs neutral 0.3 (the `bank` shadow scorer is the bank-native
answer, vi-bank-scorecard). The shadow `moat.coverage` block will
quantify both across the full universe at the next refresh.

## FCF lineage — the vi-thai-cashflow-fix cross-ref, resolved

**The v2 moat sub-score is NOT fed by derived FCF.** Code-verified
2026-12-30: `set_fcf` (written into the fundamentals cache by
`scripts/vi-fcf-derive.py`, card vi-thai-cashflow-fix, 94.3% TH
coverage) has **zero consumers** — no scorer, paper, or backtest path
reads it. The moat proxies' cash-flow-adjacent input is
`annualCapitalExpenditure` straight from the Yahoo
timeseries endpoint — the same source the v2 backtest evidence
(docs/reports/vi-backtest-v2-2026-12-13.md) was computed on.

The genuinely FCF-fed legs are elsewhere in the score and also do NOT
use `set_fcf`: `balance_sheet.fcf_s` and `valuation` (`fcf_yield`,
`oe_per_share` -> `iv_fcf`) read `annualFreeCashFlow` from timeseries.
Per the vi-fcf-derive report that endpoint still serves FCF/OCF/capex
for *most* .BK names with spotty coverage on a few — `set_fcf` was
built as the fallback pool for exactly that gap, but no scorer variant
consumes it yet.

Coverage caveat the new shadow reporting now exposes: for .BK names
where timeseries lacks `annualCapitalExpenditure` /
`annualResearchAndDevelopment` / `annualOperatingRevenue`, the
corresponding moat inputs stay `None` and the leg falls to its neutral
term — the pillar can still be partially flat on TH names even under
v2. The per-refresh `moat.coverage` block (below) counts exactly this.

Trigger for a follow-up: if the next refresh shows TH `capex_rev` or
`rd_rev` coverage well below the universe size, the fix is a v2-only
fallback — e.g. `set_fcf.years[latest].disclosed_icf` (~capex+other
investing, sign-flipped) as a `capex_rev` proxy — filed as its own
card; NOT wired speculatively here because `disclosed_icf` != capex
(M&A/investments contaminate it) and the proxy was validated on
Yahoo capex.

## Shadow reporting (this dispatch's code change)

`scripts/vi-paper.py` — additive, mark-only, live selection untouched:

- `fetch_scores` now stores `comps` (full component breakdown) and
  `moat_inputs` (revenue, capex_rev, rd_rev, has_rd, op/gp margin CVs)
  under `row['alt'][scorer]` for every shadow scorer, and
  `row['moat_inputs']` for the live v1 row (documents the flat
  profile).
- `variant_view` passes `comps`/`moat_inputs` through to variant
  views.
- `_shadow_moat(variant, rows, sel)` builds the report block for
  `scorer == "v2"` variants only: `coverage` = per-input
  present/total counts across the scored universe, `picks` = per
  selected name {sym, moat_proxies, all moat inputs}.
- Refresh writes it to `period['shadow'][id]['moat']` (persists in
  `docs/reports/vi-paper-ledger.json`) and the .md narrative prints a
  coverage + book-range line under "Shadow books vs live".

First appearance: next vi-paper refresh (quarterly cadence; scorer-v2
seeded 2026-12-15, next refresh ~2027-02-15 per vi-shadow-race-wait).

Tests: `tests/test_vi_score_v2_moat.py` (v1 flat / v2 discriminates /
margin-CV leg live), `tests/test_vi_paper_moat_report.py` (non-v2 ->
None, coverage+picks shape, variant_view pass-through). 43 vi-paper +
vi-score tests pass.

## Promotion status — bar has NOT fired

Pre-registered PROMO bar (vi-paper.py): >=4 tracked refreshes AND cum
return ahead of live AND Sharpe not worse AND >=3 of last 4 quarters
ahead. Ledger state 2026-12-30: `scorer-v2` seeded 2026-12-15 with
**0 tracked refreshes** (periods only contain the 2026-12-13 baseline;
shadow obs start at the next refresh). Bar is 0/4 — no promotion
decision card created, per spec. The v2-adoption decision itself is
gated separately on >=2 quarterly v1-vs-v2 refreshes
(vi-scorer-v2-adoption-decision, DECIDED 2026-12-23: run v2 as shadow,
revisit after 2-4 quarters).

## Verify

```
python3 -m pytest tests/test_vi_score_v2_moat.py tests/test_vi_paper_moat_report.py -q
python3 - <<'EOF'   # offline moat check
import importlib.util
spec = importlib.util.spec_from_file_location("vs", "scripts/vi-score.py")
vs = importlib.util.module_from_spec(spec); spec.loader.exec_module(vs)
# build recs like tests/test_vi_score_v2_moat.py, then:
#   vs.score(vs.compute_metrics(rec, "v2"), "TH", "v2") -> comps["moat_proxies"]
EOF
```

After next refresh: `jq '.periods[-1].shadow["scorer-v2"].moat'
docs/reports/vi-paper-ledger.json` and the "moat inputs (v2)" line in
`docs/reports/vi-paper-<date>.md`.
