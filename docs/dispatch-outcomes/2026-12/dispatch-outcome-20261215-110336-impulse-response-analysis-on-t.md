# Dispatch outcome — impulse-response-study (attempt 3)

## What was done

Ran the full impulse-response study specified on kanban card
`impulse-response-study` (OPS-2477) against the 5-variable causality
panel (xau, usd_eur→`eur`, usd_thb→`thb`, set50, set100; 2,934
inner-joined daily obs, 2014-11-07 → 2026-12-11).

Prior two attempts failed with exit=1 in ~4s CPU — provider rate-limit
crashes of the devin process itself, not task failures. This run on
tony-macbook completed cleanly.

## Deliverables (commit d3f7dd0 on dispatch branch)

- `experiments/gold-thb-usd-causality/research/impulse_response.py` —
  self-contained analysis (pandas+numpy only; VAR/OU/Newey-West/block
  bootstrap implemented manually, no statsmodels needed).
- `docs/reports/2026-12-15-impulse-response.md` — report with method,
  verdict tables, multiple-testing and ordering caveats.
- `docs/reports/2026-12-15-impulse-response.json` — machine JSON: 600
  Part-A cells (NW-t, bootstrap CIs, BH q-values), decay curves, 20
  sign-aligned pair verdicts; 25 VAR IRF metric rows + theta CIs +
  reversed-ordering sensitivity; OU levels/pairs + returns AR(1).
- `docs/ssot/jobs/experiments/2026-12-15-impulse-response-study.yml` —
  job trail (SSOT-validated by pre-commit hook).

## Key findings

- **Part A (empirical IRF):** 69–78 impulse events/var (|r|>2σ, lagged
  rolling-60d σ, ≥20d non-overlap). Sign×tercile cells are thin
  (n=8–16) — treated as exploratory; pooled pair verdicts are the
  evidence. Only robust-looking propagation: xau→SET (+0.6%/20d
  sign-aligned, symmetric) and set50→thb (−0.36%/20d); cell-level
  survivors are equity→macro leads (set50→eur/xau/thb, n≈15).
- **Part B (VAR(2) Cholesky IRFs, h=0..60, 500-rep MBB CIs):** own-shock
  half-life ~0.5–0.7d with slight h1 reversal; the ONLY robust
  cross-transmission is thb→SET ≈ −0.2% **same-day** (CI excludes 0,
  survives ordering reversal at half magnitude) — contemporaneous
  co-movement, not a tradeable lead. set50/set100 are
  Cholesky-inseparable (~99% corr) — attribution swaps exactly under
  ordering reversal.
- **Mean reversion:** OU κ mostly insignificant on levels (only eur
  κ_t=2.95, eur−thb spread κ_t=3.74, HL 91–233d); returns AR(1) ≈ 0.
  IRF decay (days) and OU half-life (months) documented as distinct
  objects — no short-horizon reversion edge on this panel.
- **Tradeable structure:** none cleared the bar → no registry/wiki
  entry (negative result documented per done-when). xau→SET tail
  comovement filed as watch item only.
- **god-mean-reversion cross-validation:** that card is still
  in-flight on con01 (no estimates published); this study's OU table
  uses the identical estimator (OLS Δy on y_{t−1}) for direct
  comparison when it lands.

## How to verify

```bash
cd experiments/gold-thb-usd-causality
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  research/impulse_response.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out-json ../../docs/reports/2026-12-15-impulse-response.json
```

Re-run reproduces the committed JSON (seeded RNGs). Report + JSON are
the review surface; card comms has the summary.

lessons:
  - Sign-x-tercile event-study grids on ~70 events/var yield n=8-16 per
    cell — cell stats are exploratory; pool to pair level for inference.
  - Raw pooled impulse responses CANCEL under symmetric propagation —
    sign-align before averaging and keep raw up/down context (thb->SET
    +0.84%/20d aligned was an asymmetry artifact).
  - Cholesky IRFs cannot separate ~99%-correlated assets — always run an
    ordering-reversal sensitivity before quoting cross-IRFs.
  - Empirical tail comovement can be ~100x the linear VAR IRF —
    divergence means regime clustering, not stable propagation.
  - tony-macbook has a synced exec checkout at ~/CascadeProjects/chaba
    with the experiment .venv (pandas+numpy, no statsmodels); system
    python3 has no pandas — reuse that venv read-only.
