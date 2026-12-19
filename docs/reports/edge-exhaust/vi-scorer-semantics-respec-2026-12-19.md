# VI scorer semantics respec — do the v1abs PIT approximations explain the rank gap? (2026-12-19)

Card `vi-scorer-semantics-respec` (OPS-2452 follow-on). Question: do the
four documented v1abs approximations in the PIT book sim — insiders
neutral 0.3, 5y-div-yield proxied by `div_consistency>0`, margin-CV
from timeseries, FCF-depth by panel-year count — explain why
`pit:rank` beat `pit:v1abs` by ~37pp total return (+47.0pp vs +10.4pp
excess) on the identical PIT universe and picks schedule?

**Verdict: No — not primarily.** The approximations are second-order
score perturbations (bounded ~±3–8 pts on a 0–100 score per name); the
gap is driven by scorer *geometry* — absolute saturating thresholds +
an absolute 60-gate + IV/MOS gate vs cross-sectional metric-level
percentile ranks — interacting with universe composition. The decisive
evidence: the SAME approximations run on `current80` produce the
OPPOSITE sign (v1abs beats rank there), and one approximation
(margin-CV) makes PIT v1abs strictly *more* informative than the live
scorer it approximates.

## Evidence base

`docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json` (TR
prices) and `vi-th-pit-book-2026-12-15.json` (raw prices) — identical
selection, only mark-to-market differs; conclusions replicate in both.

| leg | universe | scorer | total | excess vs bench | Sharpe | maxDD |
|---|---|---|---|---|---|---|
| pit | PIT TH (SET50/100 ∪ turnover, delisted incl.) | v1abs | −0.2% | +10.4pp | 0.09 | −47.2% |
| pit | same | rank | +36.4% | +47.0pp | 0.48 | −26.9% |
| current80 | today's top-80 turnover (survivors) | v1abs | +61.8% | +32.2pp | 0.70 | −25.9% |
| current80 | same | rank | +56.6% | +27.1pp | 0.68 | −27.5% |

Both PIT benches are identical (−10.6% TR) — the entire gap is book
selection, not benchmark. Raw-price run: pit rank +32.8pp vs v1abs
+3.5pp excess; current80 v1abs +19.6pp vs rank +13.5pp — same pattern.

## A. Bounding the four approximations

Component weights (score = Σ comp·w, w sums to 100): profitability 20,
earnings_consistency 15, balance_sheet 20, moat_proxies 15,
owner_alignment 10, valuation 20. Per-name score deltas vs a
hypothetical faithful-live v1abs:

| approximation | mechanism | max Δscore | typical direction vs live |
|---|---|---|---|
| insiders neutral 0.3 | live `sat(ins,0.30)`≈1.0 for most TH large caps; PIT flat 0.3 inside `0.45·ins_s` of owner_alignment | ~3.2 pts | **down** for high-insider names (most of the universe) |
| div 5y proxy | live needs `dy>0 AND dy5>0` (+0.4 `dividend_rate` fallback); PIT gives +0.5 for `div_consistency>0` (any div in ~5.5y) | ~2.3 pts | ambiguous; PIT slightly generous |
| margin-CV timeseries | live v1 reads quoteSummary `op_margin_cv` — gutted upstream → `stab_s`=0.3 flat; PIT uses real CV → `1/(1+cv)` | ~8 pts combined (profitability 0.25w + moat 0.45w) | **up** for stable-margin names — PIT v1abs is *richer* than live here |
| FCF-depth = panel FYs | live gates `fcf_s` on `fcf_years>=3` (last-5y FCF obs); PIT gates on `n_fy` (whole panel depth, ~always ≥3) | ~5.6 pts | **up** — over-credits FCF-sparse names |

Two of the four (insiders, 5y-yield) are *unavoidable* PIT
approximations — no historical insider-ownership or 5y-average-yield
source exists in the dataset; neutral 0.3 is also the live scorer's own
missing-data default. The other two (margin-CV, FCF-depth) err in
v1abs's *favor*.

## B. Why they don't explain the gap

1. **Same approximations, opposite sign.** `current80:v1abs` beats
   `current80:rank` on both price modes (+32.2 vs +27.1pp TR excess;
   +19.6 vs +13.5pp raw). The approximation set is identical across
   universes — if it destroyed v1abs's edge it would hurt on current80
   too. The gap is a scorer×universe interaction.
2. **Margin-CV flatters, not flattens.** PIT v1abs sees real margin
   stability where live v1 sees a constant 0.3 — strictly more
   information, so it cannot be the source of underperformance.
3. **Magnitude vs geometry.** ±3–8 score points can flip names across
   the absolute 60-gate, but the observed book divergence is
   near-total: on PIT, pick-set Jaccard between v1abs and rank falls
   to 0.07–0.30 through 2024–2026 (mean 0.38 over 18 quarters; early
   2022–23H1 overlap was 0.67–0.88 before diverging). The scorers are
   selecting *different portfolios*, not perturbing the same one.
4. **The binding structure differs, not the inputs.** v1abs saturates:
   component subscores hit ceilings (sat() targets), compressing the
   top of the distribution, then an absolute score≥60 AND
   px≤0.77·IV gate decides — with a top-quintile fallback that fires
   *episodically* (pit:v1abs fell back 4 consecutive quarters
   2023-06→2024-04 holding ~21-name books). pit:rank has no absolute
   floor — every name gets a relative percentile, the ≥60 gate passes
   a stable top slice, and its 6 fallbacks (2024H2→2026) still pick
   the cross-sectional top.

## C. What actually drives the gap (selection data)

- **Per-quarter excess (rank − v1abs), TR run:** the gap compounds
  from many moderate differences plus a few large ones — 2024-04
  (+17.9% vs +4.5% book), 2025-01 (+13.7% vs +4.6%), 2026-03
  (−0.7% vs −12.7%), 2024-09 (+0.5% vs −11.0%). No single regime
  story; it's persistent small divergence compounding.
- **Name-level divergence (PIT, 2024+):** v1abs persistently holds
  SPRC/SIRI/ORI/TU/SAWAD/EGCO; rank holds TISCO/TOA/BH/ICHI/PRM/
  HMPRO/PTTGC/M/TTB/KCE — near-disjoint books. On current80 the same
  scorers also diverge (jaccard →0.05 by 2026-09) yet v1abs wins —
  the *direction* of divergence is universe-dependent, consistent
  with absolute thresholds binding differently on a wider-quality-
  dispersion candidate set (PIT includes distressed/delisted names
  current80 can never hold).
- **Fallback asymmetry is real but not one-sided:** pit:v1abs 4
  quintile fallbacks vs pit:rank 6; current80:v1abs 7 vs rank 10.
  Rank falls back *more* often yet wins — the fallback pick quality
  (cross-sectional top vs absolute-top) matters more than frequency.

## D. Caveats / what was NOT done

- **No PIT ablation re-run.** The metric-panel caches
  (`data/vi-th-pit-book`, `data/vi-backtest`) live on the sim host,
  not in this worktree; re-running 18 quarters × ~200 symbols of
  Yahoo fetches was out of scope. The evaluation above is analytical
  + selection-data-driven. A definitive ablation (v1abs with live-
  faithful inputs) is partly *impossible* PIT — insider% and 5y-yield
  have no historical source; only margin-CV/FCF-depth are testable
  and both favor v1abs.
- Score-level approximation effects could still shift *which* names
  cross the 60-gate in marginal cases — that's noise around the
  structural conclusion, not a refutation of it. If a future ablation
  isolates >10pp of the gap to approximations, revisit.

## E. Forward-race registration (the "and/or" deliverable)

Two rank shadows now race in `scripts/vi-paper.py` `SHADOW_VARIANTS`:

- `v1-rank-q` / `v1-rank-top6` (OPS-2566, landed 2026-12-18): composite
  v1 score → within-universe percentile, gate ≥80. Cheaper
  approximation of rank semantics.
- **`vbt-rank` (this card): the faithful pit:rank scorer** —
  `vietc.metrics_at` rebuilds each name's PIT fundamentals panel
  (150d publication lag, same as the backtest) from the
  vi-backtest annual-timeseries cache (refetched on the
  FUND_MAX_AGE_DAYS cadence via `fetch_rank_panels`), every
  `METRIC_MAP` metric percentile-ranked cross-sectionally, component
  = mean metric rank, total = `WEIGHTS`-weighted with
  `MIN_COMPONENTS` floor; gate = rank score ≥60 AND the live MOS flag
  (the shared-IV leg pit:rank used). Mark-only; live selector
  untouched. This closes the gap the OPS-2566 card itself flagged
  ("percentile OF the v1 total score… a metric-level rank scorer can
  be a follow-up").

Post-merge action (same as OPS-2566): run
`python3 scripts/vi-paper.py seed-shadow` on the tony-dell exec
checkout to seed `vbt-rank` (and any other untracked variants)
immediately rather than losing ~3 months until the 2027-02-15
quarterly refresh.

## How to verify

- Numbers: `docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`
  → `sims["pit:v1abs"|"pit:rank"|"current80:*"]["selections"]`
  (per-quarter picks/rules) and `["quarters"]` (per-quarter returns);
  `scorecard.md` for the consolidated read.
- Code: `scripts/vi-paper.py` → `SHADOW_VARIANTS` (`vbt-rank`),
  `_rankvbt_view`, `fetch_rank_panels`; semantics mirror
  `scripts/vi-th-pit-book.py::rank_scores` + `vi-backtest.py::
  build_panel` (METRIC_MAP/WEIGHTS/_ranks/MIN_COMPONENTS).
- Tests: `tests/test_vi_paper_rankvbt_shadow.py` (10 tests, synthetic
  panels — no network).
