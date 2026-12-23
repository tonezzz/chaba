# Phase B2 results — feature models vs emp-CDF at mid-tier jumps (OPS-2437)

Run: 2026-12-15, ~20min wall on tony-dell (v3: LR-first ordering +
OMP_NUM_THREADS=2 — v2's HGB-first order produced 0 cells in 3h under
OpenMP oversubscription). 216 cells, 0 errors.
Cells: `cells.jsonl` (this dir); score arrays on tony-dell at
`experiments/gold-thb-usd-causality/data/phaseB2_scores/` (17MB npy,
gitignored); script: `../jh_phaseB2.py`.

## Grid

- LR: legs{usd,thb} × sets{A,B,AB,ABV} × thr{0.5,1.0,1.5%} ×
  dir{up,dn,abs} × h{1,5} — production-exact monthly walk-forward (144)
- HGB: legs × sets{AB,ABV} × thr{1.0,1.5%} × dir × h5 — quarterly
  refits, screening cadence (24)
- emp-CDF + era splits on thr{0.5,1.0,1.5,2.5%} × dir × h × legs (48)

Metrics per cell: top-decile lift, Brier vs climatology, era splits
(e_91_05 / e_06_15 / e_16p).

## Headline findings

1. **emp-CDF beats every feature model at every tier, both legs.**
   Best-LR lift is consistently 5–15% below emp at the same
   (thr, dir, h). HGB reduced grid also lands below emp.

2. **Feature set "A" (gold-local only) wins 33/36 LR cells** — B
   (credit/FRED) wins 2, AB 1. The credit complex adds ~nothing at
   mid-tier magnitudes; it was a tail-regime detector.

3. **Volume features add literally nothing**: mean(ABV − AB) lift
   delta = −0.000 across 36 paired cells. `vol_ratio_d` hypothesis
   dead at daily frequency for jump-magnitude prediction.

4. **Era splits: emp survives everywhere.** thr 1.0–1.5% lifts stay
   >1.2 in all three eras (mostly >1.5); thr 2.5% = 3.3–5.0. The
   mid-tier signal is not a single-regime artifact. e_16p is
   typically the strongest era — signal is intact recently.

5. h5 lift compresses mechanically (higher base rate) but stays
   >1.3 at thr≥1.0% — horizon doesn't kill the signal.

## Representative lifts (top-decile, h5, best-per-tier)

| thr | usd emp up/dn/abs | thb emp up/dn/abs |
|---|---|---|
| 0.5% | 1.31/1.33/1.11 | 1.17/—/— |
| 1.0% | 1.81/1.76/1.52 | 1.54/1.59/1.35 |
| 1.5% | 2.45/2.37/2.06 | 2.18/2.18/1.89 |
| 2.5% | 4.47/3.94/3.90 | 4.00/3.27/3.50 |

(LR best at same cells is ~0.1–0.3 lower throughout; see cells.jsonl.)

## Verdict vs pre-registered gate

Gate was: tier/scorer earns a second look only if lift >~1.5 surviving
an era split.

- emp @ 2.5%: PASS (production tier, already live)
- emp @ 1.5%: PASS (2.0–2.9 all-era)
- emp @ 1.0%: PASS-borderline (1.5–2.2, weakest era ~1.1–1.5)
- emp @ 0.5%: FAIL-ish (1.1–1.6, e_06_15 often ~1.0) — sub-0.5% moves
  look idiosyncratic at daily frequency
- LR/HGB feature models: FAIL to beat emp anywhere → no production
  candidate; credit-complex remains tail-only value

## Follow-ups

- Mid-tier emp columns (thr 1.0%/1.5%) are the productization
  candidate — machinery exists in jump_hazard.emp_walk_forward.
- DL retry (OPS-2518 phase-2) deprioritized: feature models show no
  headroom over emp at mid tiers; DL would need a reason beyond
  "features might help".
