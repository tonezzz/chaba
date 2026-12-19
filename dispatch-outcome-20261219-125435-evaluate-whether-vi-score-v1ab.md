# Dispatch outcome — vi-scorer-semantics-respec (2026-12-19)

Card `vi-scorer-semantics-respec` (OPS-2452). Commit `91a9c873411` on
`dispatch/20261219-125435-evaluate-whether-vi-score-v1ab` (not pushed).

## What was found

**Evaluation verdict: the four v1abs PIT approximations do NOT explain
the rank-vs-v1abs gap.** Analysis of
`docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`
selections/quarters (raw-price twin agrees):

- Same approximations, opposite sign: `current80:v1abs` BEATS
  `current80:rank` (+32.2pp vs +27.1pp TR excess; +19.6 vs +13.5 raw)
  while `pit:rank` crushes `pit:v1abs` (+47.0 vs +10.4pp). Universe
  interaction, not approximation artifact.
- Approximation bounds are ~±3–8 score pts/name; margin-CV makes PIT
  v1abs *richer* than live v1 (real CV vs gutted-quoteSummary 0.3
  default); insiders/dy5 are unavoidable PIT approximations anyway.
- Real driver = scorer geometry: absolute saturating thresholds +
  score≥60 & px≤0.77·IV gate + episodic top-quintile fallback vs
  cross-sectional metric-level percentile ranks. PIT pick-set Jaccard
  between scorers decays to 0.07–0.30 in 2024–2026 — near-disjoint
  books (v1abs: SPRC/SIRI/ORI/TU; rank: TISCO/TOA/BH/ICHI/PRM…).
- Both PIT benches identical (−10.6%) → gap is pure selection.

Full write-up:
`docs/reports/edge-exhaust/vi-scorer-semantics-respec-2026-12-19.md`.

## What changed

- `scripts/vi-paper.py`: new SHADOW_VARIANTS entry **`vbt-rank`** —
  the faithful pit:rank scorer (vi-backtest `metrics_at` on the
  annual panel, 150d publication lag, METRIC_MAP/WEIGHTS/_ranks/
  MIN_COMPONENTS; gate = rank≥60 & live mos_flag). New `rankvbt`
  projection in `variant_view`/`_rankvbt_view`, `fetch_rank_panels`
  (FUND_MAX_AGE_DAYS cache cadence, parallel), `_last_bar_date`
  (weekend-safe score date), optional vietc/today/rank_panels kwargs
  plumbed through `shadow_select`/`live_select`/refresh/`seed-shadow`.
  Mark-only; live selector untouched; promotion machinery unchanged.
- `tests/test_vi_paper_rankvbt_shadow.py`: 10 tests, synthetic panels,
  real vi-backtest module, no network — all pass (25/25 with the
  existing vi-paper suites).
- `docs/ssot/jobs/trading/2026-12-19-vi-paper-vbt-rank-shadow.yml`:
  decision/runbook trail incl. post-merge seed instruction.

Note: `v1-rank-q`/`v1-rank-top6` (composite-score percentile) were
already registered by sibling card vi-paper-rank-shadow-variant
(2026-12-18); `vbt-rank` is the metric-level faithful variant that
card flagged as follow-up. The committed ledger snapshot predates both
rank variants — post-merge `seed-shadow` on tony-dell is required for
either to track before the 2027-02-15 quarterly refresh.

## How to verify

- `python3 -m pytest tests/test_vi_paper_rankvbt_shadow.py
  tests/test_vi_paper_rank_shadow.py tests/test_vi_paper_promo.py`
- Report numbers trace to the two `vi-th-pit-book*2026-12-15.json`
  sims' `selections`/`quarters` blocks.
- Post-merge: `python3 scripts/vi-paper.py seed-shadow` on the
  tony-dell exec checkout seeds `vbt-rank` (+ any untracked
  variants); first rankvbt panel fetch is cold (~80 names × 2
  windows, parallel) then cache-cadence.

## Not done / caveats

- No PIT sim re-run (metric-panel caches live on the sim host, not in
  this worktree); evaluation is analytical + selection-data-driven.
  A live-faithful v1abs ablation is partly impossible PIT anyway
  (no historical insider%/5y-yield source).
- `answers.jsonl`: no operator replies pending.

lessons:
- vi-paper SHADOW_VARIANTS support three projection shapes now: none
  (scorer/alt fields), 'pct' (composite-score percentile), 'rankvbt'
  (metric-level vi-backtest rank via vietc.metrics_at + annual panel).
- vietc.metrics_at needs a trading-day score_date — use the latest
  bar date across bars_map, not `today`, or weekend runs score nobody.
- fetch_rank_panels freshness = cache mtime vs FUND_MAX_AGE_DAYS;
  vi-backtest TS caches live at vietc._ts_cache(sym) under
  data/vi-backtest on the exec checkout.
- The committed docs/reports/vi-paper-ledger.json lags the live
  ledger on tony-dell; shadow-seed status must be checked there, not
  in the repo snapshot.
