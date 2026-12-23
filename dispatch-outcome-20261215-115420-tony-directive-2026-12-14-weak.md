# Dispatch outcome — scorer-sanity-harness-bounds-checks-dege-8bcbfb

## What changed

- **`scripts/vi-score-sanity.py`** (new): read-only post-score validator.
  Auto-discovers every committed scorecard under `docs/reports/*.json`
  (any `results[]` rows with `symbol`+`score` — currently run-1
  phase0, run-2 dispatch-variant, vi-us EDGAR scores + 2 pilots).
  Never refetches: run-1/vi-us rows carry equity, shares, market_cap,
  ni/fcf histories inline, so all checks run on committed data.
  - OUTPUT bounds: `iv_px_band` (IV/px outside [0.2,5]),
    `fcf_yield_band` (outside [-50%,100%]), `pe_band` (>200),
    `pe_neg_earnings`, `div_yield_band` (outside [-5%,15%]),
    `score_bounds` ([0,100] → error), `subscore_sum` (subscores/
    components don't recompute to the score).
  - INPUT plausibility: `neg_equity_iv`, `shares_bounds`
    ([1e4,1e11] — catches unit-scale bugs), `shares_mktcap` (>50%
    divergence), `revenue_assets` (>3x; no employee count exists in
    the reports so revenue/employee is not checkable — documented),
    `yoy_jump` (NI/FCF consecutive-year >5x, same-sign only).
  - MODEL-MISMATCH: `SECTOR_RULES` table — Financial
    Services/Financials/Real Estate → `model_may_not_fit_sector`
    (warn, fcf_yield_band downgraded to info); Utilities →
    `model_fit_degraded` (info).
  - VERSION DRIFT: pairwise score deltas >5pts across all report
    pairs, one collapsed flag per symbol + full pair list in
    top-level `drift`.
  - Severity tiers: error > degenerate > warn > info > clean.
- **`scripts/vi-assess.py`**: loads newest `scorer-sanity-*.json`;
  drafts get a `score_sanity` forensic line in block 3, front-matter
  `sanity_worst`/`sanity_flags`, and an index `note` for
  error/degenerate names.
- **Reports**: `docs/reports/scorer-sanity-2026-12-15.{md,json}`
  (211 names: 48 degenerate, 109 warn, 0 error, 219 drift pairs);
  `docs/reports/vi-us-scores-2026-12-15.{json,md}` (FOX/FOXA scored
  to reproduce the known-live case).
- **Trail**: `docs/ssot/jobs/analysis/2026-12-15-vi-score-sanity.yml`.

## Verified known-live cases

- **BKNG** — degenerate: iv/px=14.6x, fcf_yield=158%, div_yield=24.6%,
  negative equity + positive IV. (vi-us EDGAR score; raw gate=true
  in vi-us-scores-2026-12-14 but OPS-2440 already marks it
  gate-ineligible — harness independently confirms.)
- **FOX/FOXA** — degenerate, reproduced live via
  `vi-us-score.py --symbols FOX FOXA`: IV=$61.6B vs px=$62.
  Root cause found: `vi-us-edgar.py` unit-scale heuristic trusts a
  stale dei cover fact (single 2019 entry, val=1) as magnitude anchor
  and rescales the good wavg series (~4.3e8) by 1e-9 → shares=0.421.
  Filed follow-up card **OPS-2529**
  (vi-us-edgar-fox-shares-0-421-unit-scale-b178e5).
- **AMATA.BK** — warn: 13.4pt version drift (run-1 74.1 vs run-2
  87.5) + Real-Estate model-mismatch.
- **Gate-passer audit**: 23 gate rows — BKNG, FOX, FOXA pass raw
  gates but are degenerate; trustworthy gate-passers are TH names
  (TOA, SYNTEC, TOP, CK, QH) + CMCSA.

## How to verify

```
python3 scripts/vi-score-sanity.py          # regenerates the report
python3 scripts/vi-assess.py BKNG FOX --no-network --outdir /tmp/x
```

## Notes / decisions

- Chose post-score validator over vi-score.py pipeline wiring on
  purpose: degenerate outputs come from three different scorers/data
  paths; a report-level audit covers all of them. vi-assess consumes
  the JSON so flags reach human review.
- Prior 4 dispatch attempts failed in ~6s (infra/rate-limit, no code
  ran); this attempt is the first real execution.

lessons:
- Scorecard reports embed full fundamentals (equity/shares/histories) in run-1 and vi-us rows — a post-score validator needs zero network; check report schema before assuming caches are required.
- Yahoo/EDGAR unit heterogeneity strikes twice: FOX dei cover fact val=1 (2019, stale) poisoned the wavg-share magnitude anchor -> shares=0.421 -> IV $61.6B; absolute bounds checks (shares in [1e4,1e11]) catch what relative checks miss when market_cap is scaled consistently wrong.
- Pairwise version-drift across 5 scorecard reports explodes (219 pairs); collapse to one max-delta flag per symbol and keep pairs in a top-level array or per-name flags become unreadable.
- dispatch worktrees have no data/ caches (gitignored) — harnesses must degrade gracefully on committed reports only.
