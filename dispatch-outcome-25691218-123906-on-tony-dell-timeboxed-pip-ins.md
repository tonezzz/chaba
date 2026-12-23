# Dispatch outcome — signal-geom-tda-pilot (OPS-2576)

## What was done

TDA crash early-warning pilot on tony-dell lab data (SET, XAU-USD,
XAU-THB daily closes from
`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`):

- `pip install ripser persim` into worktree-local `.venv-tda`
  (ripser 0.7.1, persim 0.4.3 — both install clean on Python 3.14;
  persim's landscape API is class-bound so landscape Lp norms are
  computed inline in the script).
- New script `experiments/gold-thb-usd-causality/research/tda_pilot.py`:
  rolling 250-return windows step 5d, z-scored per window, Takens
  embedding variants (4,2)/(3,1)/(5,3), ripser VR PH (maxdim=1),
  H0/H1 stats + landscape norms, causal expanding-percentile alarms
  (q=0.90) vs rv20-vol baseline, scored against 7 computed max-drawdown
  episodes (SET 2008/2015-16/2020/2022; gold taper-2013/covid/2022 on
  both XAU-USD and XAU-THB).
- ~6 min compute, 9,162 feature rows.

## Result — documented negative

No TDA alarm definition gives consistent pre-onset warnings:

- Primary variant (m4_t2): best pre-hit 2/4 SET, 2/3 gold (gold's
  taper-2013 is structurally untestable — first ranked window
  2013-02/05 postdates the 2012-09/10 onset).
- Best overall cell `set × (3,1) × h1_entropy` hits 4/4 but collapses
  to 2/4 at the other two embeddings — fragile, driven by 1–3 isolated
  alarms per episode.
- FAR 0.05–0.21 vs vol baseline 0.044–0.10; TDA features are ~uncorrelated
  with vol (|ρ|≤0.18) yet still don't front-run drawdowns.
- Threshold sweep (q=0.90/0.95/0.975 × sustained≥1/≥3) produces a
  different winner every cell — ~99 alarm definitions screened.
- "Any alarm in prior 250d" is near-vacuous at FAR≥5% (iid hit prob
  ~97–100%/episode); honest read is below the noise floor.

Per spec: no regime-overlay card filed. Report +
machine-readable JSON + feature CSV committed on the dispatch branch.

## Deliverables

- `docs/reports/edge-exhaust/tda-pilot-2026-12-18.md` — full report
- `docs/reports/edge-exhaust/tda-pilot-2026-12-18.json` — episodes + scores
- `docs/reports/edge-exhaust/tda-pilot-2026-12-18-features.csv.gz` — per-window features
- `experiments/gold-thb-usd-causality/research/tda_pilot.py` — reproducible script (`--score-only` rescores from CSV)

## Verify

```
.venv-tda/bin/python experiments/gold-thb-usd-causality/research/tda_pilot.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust --score-only
```

## Lessons

- venvs don't see system pandas: `pip install ripser persim` alone leaves
  pandas missing — install `pandas` explicitly (3.1.2 works).
- persim 0.4.3 exposes `PersistenceLandscaper`/`PersLandscapeExact`
  classes, not a `landscapes()` function; computing tent-function
  landscape norms inline is ~25 lines and easier to audit.
- `Series.idxmin()` returns the index *label* (Timestamp), not a
  position — use `s.index[np.argmin(s.values)]`.
- A constant feature under expanding-percentile rank scores rank=1.0
  forever (degenerate alarm, FAR=1.0) — always drop zero-variance
  columns before scoring (h0_n = n_pts−1 bit us).
- "Any alarm within N days before onset" metrics are vacuous when the
  alarm's own FAR × window-count ≈ 1 — report the iid hit-probability
  floor alongside raw hit counts.
