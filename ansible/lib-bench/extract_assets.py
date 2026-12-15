#!/usr/bin/env python3
"""extract_assets — regenerate lib-bench fixture matrices (BEN-2520).

The pinned fixtures in ./assets/ are the comparability anchor: every
bench run across hosts and time must score the SAME matrices, so they
are committed to git rather than regenerated per-run. This script
exists to (re)build them deliberately when a refresh is wanted.

Provenance of the v1 fixtures (extracted 2026-12-15 from the
gold-thb-usd-causality experiment on tony-dell):

  gbdt_matrix.npz
    Xtr (1260x30), ytr, Xte (30x30), fcols[30]
    Real walk-forward matrix from research/jump_hazard.py, usd leg,
    feature set "AB_combined" (PHASE1 + PHASE2, see fcols in the npz).
    ytr base rate ~0.47 -> mid-tier jump label (small-threshold
    exceedance), not the production 2.5% tail label. Rows are the
    trailing TRAIN window used for one monthly refit; Xte is the
    following scored block.

  knn_matrix.npz
    Xtr (8000x6), Xq (400x6) — synthetic Gaussian clusters shaped like
    the knn_dist_pct feature neighbourhood; stresses predict-time
    neighbour search, not fit.

  rolling_matrix.npz
    xau (10986,), thb (10986,) — daily return series from the merged
    35y masters (xau_usd_spliced.csv + usd_thb extended). Exercises
    rolling-mean/vol kernels at production length.

  load_matrix.csv
    10986 rows x ~30 cols — the merged daily feature frame (prices,
    returns, hazard score columns) in the shape jump_hazard consumes.

Refresh procedure: run on tony-dell inside the experiment venv so the
jump_hazard loaders resolve, then copy outputs over ./assets/ and
commit. Do NOT regenerate casually — new fixtures invalidate
cross-run comparisons; bump a fixture version instead.
"""
import numpy as np
import pandas as pd

# Fixture regeneration is deliberately not automated end-to-end: the
# original extraction was a one-off session script whose exact window
# choices were empirical. When refreshing, rebuild each asset by hand
# against the specs above and diff shapes/base-rates before committing.
raise SystemExit(
    "extract_assets is a provenance document, not a runnable extractor. "
    "See docstring; rebuild fixtures manually against research/jump_hazard.py."
)
