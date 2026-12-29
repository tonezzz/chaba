# Dispatch outcome — set-anomaly-sector-bank (2026-12-22)

## What was done

Evaluated the recurring `sector-momfit-cluster` anomaly (R1 of
`live/set_anomaly_scan.py`) that fired on BANK (x5 mom6>0 gainers
across 2 runs since 2026-12-15; siblings TRANS x5, FOOD x3) in a FLAT
regime (SET mom6 −8.4%).

New script `experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`
reuses the OPS-2601 loaders (`set_daily_gainer_eval.py` /
`set_sector_rotation.py`) against the shared data tier
(`$DATA_DIR/gold-thb-usd-causality/data`, panel through 2026-12-18,
4860 trading days). Deliverables:

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — verdict report
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — full stats,
  per-cluster-day rows, BANK detail

## Findings / verdict

**No incremental tradeable edge — close.** Cluster conditioning adds
only +0.3–0.9pp fwd21 over the already-evaluated OPS-2601 continuation
baseline (top-tercile sector + mom6>0 gainer) in up regimes; sector-level
increment +0.3–0.7pp. Repeat clusters (the actual R1 recurrence) are
directionally stronger but small-n. The gated single-leg sim shows net
Sharpe ~1.04–1.06 at h21 **in-sample only**, and holds zero positions in
the current FLAT regime — same gate structure as sector-mom12 and
set-daily-gainer-ls. BANK specifically: +2.55% sec fwd21 (n=100 up-regime)
vs +1.53% top-tercile baseline — above average, below CONMAT/ETRON/CONS.
The dead-cat-dominant phenotype mix in today's scan points at the leg
already REJECTED by OPS-2638 (`set-daily-gainer-ls`: borrow coverage
~47% < 50% bar). No strategy-registry change; report logged as evidence.

## How to verify

```
cd experiments/gold-thb-usd-causality
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python pandas numpy
.venv/bin/python research/set_sector_momfit_cluster_eval.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" --from 2007-01-01 \
  --out docs/reports   # run from repo root for correct --out path
```

Note: `--out` is relative to CWD — run the script from the repo root or
pass an absolute path (first run wrote under the experiment dir; moved).

## spec_coverage

- item: "Evaluate whether the clustered sector or dominant phenotype carries forward-return edge net of 0.15%/leg"
  status: done
  note: "member-stock + sector-level fwd1/5/21 vs top-tercile baselines, regime-split, net-of-cost; gated daily sim in report §Results"
- item: "extend the OPS-2601 event-study machinery (research/set_daily_gainer_eval.py loaders)"
  status: done
  note: "new research/set_sector_momfit_cluster_eval.py imports dge/ssr loaders directly"
- item: "If the pattern already has a verdict (dead-cat reversion REJECTED), say so and close"
  status: done
  note: "verdict: no incremental edge beyond set-daily-gainer-ls (reject) / sector-mom12-ls (candidate); report recommends close, no registry change"

lessons:
- `--out` args in these eval scripts are CWD-relative — dispatch runs from experiments/<exp>/ so reports land in the wrong docs/reports; pass absolute paths or run from repo root.
- pandas 3.x `df[Index_of_labels]` column selection silently misbehaves on large frames (70GiB alloc); use a stacked-Series `.get((day,sector))` lookup for per-cell tercile maps.
- The anomaly scan's "gainer" = top-25 by chg with no magnitude floor; evals using ≥+3% capture only the tradeable subset — worth noting when comparing counts.
- Sector-momfit-cluster R1 events are regime-gated like everything else in this program: edge exists only when SET mom6>0, so anomalies fired in FLAT regimes are structurally untradeable regardless of in-sample stats.
