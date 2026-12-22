# Dispatch outcome — set-anomaly-sector-food (OPS-3072)

## Result: already adjudicated upstream — no-op close

The recurring anomaly R1 (`sector-momfit-cluster`) was already evaluated
generically by sibling card `set-anomaly-sector-bank` and merged as commit
`dd181e00a4b` ("set anomaly eval: sector-momfit-cluster (R1) — no
incremental edge"), which is an ancestor of this worktree's HEAD.

Deliverables already in repo:

- `docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`
- `experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`
  (extends OPS-2601 loaders `set_daily_gainer_eval.py` /
  `set_sector_rotation.py`, as the card spec suggested)

The eval is sector-agnostic: it pools all cluster-days across 19 fine
sectors (3,105 cluster-days / 1,621 repeat-cluster-days, 2007→2026-12-18,
net of 0.15%/unit-turnover) and reports per-sector rows in JSON
`cluster_days`. The verdict applies to the FOOD trigger identically.

## Verdict (from upstream report, applies to FOOD)

**No new tradeable edge.** Cluster conditioning adds only +0.3–0.9pp fwd21
over the already-adjudicated continuation phenotype (OPS-2601), exists only
in up regimes, and the gated h21 sim holds zero positions in the current
FLAT regime (SET mom6 −8.4%). The dead-cat short/reversion leg was already
REJECTED (`set-daily-gainer-ls` / card dead-cat-gainer-reversion-v2,
OPS-2638: borrow coverage ~47% < 50% bar).

## FOOD-specific slice (extracted from the merged JSON this session)

FOOD cluster-days: 187 total, 91 repeat (7d recurrence), latest 2026-09-17.
Sector-level fwd21 after cluster days:

| event | regime | n | sec fwd21 mean | med |
|---|---|---|---|---|
| cluster (first) | up | 58 | +0.83% | +1.12% |
| repeat | up | 70 | +0.64% | +0.35% |
| cluster (first) | dn | 38 | +0.32% | −0.21% |
| repeat | dn | 21 | +0.55% | +0.69% |

FOOD is **below** the cross-sector up-regime cluster mean (+1.87%) and the
top-tercile-sector baseline (+1.53%) — i.e., the FOOD cluster is weaker
than the already-weak generic cluster signal, not a standout. Nothing in
the FOOD trigger changes the verdict.

## spec_coverage

- item: "Evaluate whether the recurring sector-momfit-cluster pattern carries forward-return edge net of 0.15%/leg"
  status: done
  note: "Already done upstream — docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}, commit dd181e00a4b (ancestor of HEAD); verdict: no incremental edge."
- item: "Extend OPS-2601 event-study machinery (research/set_daily_gainer_eval.py loaders) to this recurring pattern"
  status: done
  note: "experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py does exactly this; sector-agnostic so covers FOOD."
- item: "If the pattern already has a verdict, say so and close"
  status: done
  note: "Verdict exists (no new tradeable edge); dead-cat reversion separately REJECTED 2026-12-18. Closed via card comms."

## lessons:

- The set-anomaly-scan files one card per triggered sector slug (TRANS/BANK/FOOD fired together on 2026-12-22) but the R1 eval is sector-agnostic — first dispatch to finish renders the verdict for all siblings; later cards should check `git log`/`docs/reports/set-sector-momfit-cluster-*` before re-running.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` `cluster_days` rows carry per-sector `sec_fwd{5,21}_pct` + `regime_up` + `repeat` flags — cheap way to slice a per-sector verdict out of the pooled eval without re-running the script.
