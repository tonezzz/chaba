# Dispatch outcome — signal-geom-causality (OPS-2577)

## What was done

Built `experiments/trading-strategy-eval/causality_screen.py` (~750
lines, sklearn-free): IDTxl-style histogram transfer entropy
(B=4 quantile bins, ky=1, kyx=2) on daily log returns for 6 nodes
(xau, thb-extended, dxy, set, mai, goldthb=xau*thb) over a
30-directed-pair x 24-cell grid (lag {0,1,2,5,10,21,42,63} x horizon
{1,5,21}d). Significance: circular-shift surrogates (NS=999) for any
dependence + FIR(63)/AR(5) linear-coupling surrogates (NS=399) to
isolate nonlinear contributions, max-statistic subsets
FRESH(L<=5)/STALE/LAG0, BH-FDR q<0.05 across directions. Same-day
correlation + Newey-West t as the coincident measure; manual Morlet
CWT wavelet coherence (pycwt absent) with AR(1) per-scale thresholds
as corroboration. Two iterations: first run exposed a cell-subset
semantics bug (treated lag>0 as "lead" when every cell is predictive);
fixed and re-ran with higher surrogate counts.

## Result

Card hypotheses REFUTED: thb->goldthb p=.092 (coincident — THB
weakness does not lead goldTHB; regime-map edge is same-day
comovement). dxy->xau p=.74 / xau->dxy .83 (coincident, c0r=-0.354).
Surviving FDR leads: dxy->thb (TE=0.034), xau->thb (.025), dxy->mai
(.015), goldthb->thb (.023, mechanical = the xau->thb channel through
the composite) — all freshest [0,1]-cell today->tomorrow channels,
all flagged [nonlin] (TE exceeds linear-coupling surrogate). Verdict
per pair: 4 leads, 9 coincident, 2 none (set/mai->goldthb).

## Deliverables

- docs/reports/edge-exhaust/causality-screen-2026-12-15.md (report)
- docs/reports/edge-exhaust/causality-screen-2026-12-15.json
- docs/reports/edge-exhaust/causality-screen-2026-12-15-grid.csv
- experiments/trading-strategy-eval/causality_screen.py
- docs/ssot/jobs/experiments/2026-12-15-causality-screen.yml (trail)

Committed on dispatch branch `dispatch/25691215-173654-on-tony-dell-
data-all-local-xa` (commit 4a777ff26dc). Not pushed, per dispatch
rails.

## How to verify

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/causality_screen.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust --ns-shift 999 --ns-lin 399
```

Full run ~10-15 min. Re-run writes the same JSON/CSV names —
surrogate p-values vary slightly by seed for borderline cells
(q~0.06-0.12: dxy->set, set<->mai).

lessons:
- Worktree lacks gitignored data/*.csv — copy needed files from `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` (same host) before running; check-ignore each file first (usd_thb.csv is tracked).
- TE grids where the target is always a forward return make EVERY cell a lead cell — keep a separate contemporaneous-corr stat instead of a lag-0 TE cell or the "coincident" verdict class degenerates.
- FIR(K=63)+AR(5) surrogates reproduce the observed linear cross-correlation function well enough (verified lag-0 0.634->0.650) to isolate nonlinear TE — a cheap, effective "does nonlinearity add anything" test.
- Wavelet coherence saturates toward 1 under scale-proportional smoothing — only AR(1)-surrogate exceedance fraction and phase-vs-scale are calibrated metrics.
- Surrogate p-values near the FDR boundary (q 0.06-0.12) flip with RNG consumption order between runs — report them as borderline, not verdicts.
