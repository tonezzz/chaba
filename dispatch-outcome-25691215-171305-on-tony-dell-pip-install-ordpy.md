# Dispatch outcome — signal-geom-determinism-screen (MED-2575)

## What was done

- Installed `ordpy` 1.3.0 (MIT) and `pyunicorn` 1.0.0 (BSD-3-Clause,
  built from sdist ~4 min) into the gold-lab venv
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv`.
  License check passed (both permissive).
- New script `experiments/trading-strategy-eval/determinism_screen.py`:
  rolling W=126/252d windows, eval every 5 trading days, on `set`,
  `mai`, `xau_thb` (xau_usd×usd_thb×0.4729). Features: permutation
  entropy (ordpy), RQA DET/LAM/L/RR (pyunicorn RecurrencePlot),
  visibility-graph degree-exponent Hurst proxy (pyunicorn
  VisibilityGraph). Targets: fwd 5/20/63d returns + rv21/rv63.
  Stats: NW-adjusted Spearman IC, quintile spreads (single-series
  analog of clustered_edge — daily_collapsed_edge degenerates to 0 on
  one-obs/day panels), IC inside lagged mtf_score buckets.
- Ran full screen (~6,100 eval rows) →
  `docs/reports/edge-exhaust/determinism-screen-2026-12-15.{md,json}`
  + `-panel.csv.gz`. README entry added.

## Findings (verdicts in report)

- **det (RQA determinism): PASS on MAI** — ret63 IC +0.21/+0.22
  (NW-t≈3) at both windows, positive in all four mtf_score regimes,
  quintile spread +6–8% (t≈2.4–3.0); beats mtf_score on returns.
  On SET/XAU it's a vol feature with asset-flipping sign.
- **vg_h/vg_deg: PASS-leaning on MAI+SET** (ret63 +0.23/+0.28 on MAI,
  t≈2.4–3.6), FAIL on XAU; consistent negative rv ICs everywhere.
- **pe: WEAK PASS on MAI only** (ret63 +0.16/+0.20, orthogonal to
  other families); saturated near 0.99 — order-3 has only 6 patterns.
- **lam/lbar: WEAK** — redundant with det.
- **mtf_score benchmark**: dominant VOL predictor (rv63 IC up to
  +0.59, t≈10 on gold) but no return edge — the answer to the card's
  question is yes for MAI returns (det/vg beat it), no for vol.

## How to verify

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/determinism_screen.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust
```

Diff `determinism-screen-2026-12-15.json` against the committed one;
the .md carries the full IC/spread/regime tables and verdicts.

## Notes

- pip installs went into the shared lab venv (outside the worktree) per
  the card's "lab venv" instruction — additive only, no existing pins
  touched. pyunicorn pulled igraph/h5py/h5netcdf/texttable/tqdm.
- xau_thb mtf_score <=-2 regime cells have n=31 (pinned >2 since
  2019-06) — flagged as anecdotes in the report, per the known pitfall.

lessons:
- `clustered_edge.daily_collapsed_edge` is degenerate on single-asset panels (one obs/day → signal minus its own baseline = 0); for single-series screens use a direct two-group Newey-West t on the quintile spread instead.
- PyPI `pyunicorn` is the COPAN complex-network/RQA toolbox — RQA measures live in `RecurrencePlot.rqa_summary()`, VG in `timeseries.VisibilityGraph` (degree sequence only; no built-in Hurst or power-law fit — fit gamma yourself, H≈(3−γ)/2).
- ordpy permutation entropy at dx=3 on daily returns saturates ~0.99 (6 patterns) — near-zero dynamic range; use dx≥4 if entropy resolution matters.
- `RecurrencePlot`/`VisibilityGraph` print "Calculating..." progress lines per call — wrap batch loops in `contextlib.redirect_stdout`.
