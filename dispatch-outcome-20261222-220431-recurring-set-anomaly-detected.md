# Dispatch outcome — set-anomaly-sector-trans (2026-12-22)

## Result

**Already adjudicated — closed with a TRANS-specific addendum, no new
eval needed.** The recurring R1 `sector-momfit-cluster` pattern was
evaluated upstream by card `set-anomaly-sector-bank`
(`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}` +
`experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`,
commit dd181e00a4b), whose event definition covers every fine sector —
TRANS was explicitly named a sibling trigger (x5, same count as this
card). Verdict there: **no new tradeable edge** — the cluster is a
restatement of the OPS-2601 continuation phenotype; edge exists only in
up regimes and the current FLAT regime (SET mom6 −8.4%) gates every
variant to zero positions.

## What this dispatch added

Per-sector cut of the parent's `cluster_days` for TRANS (the card's
trigger sector), appended to the same report + JSON:

- TRANS: 151 cluster-days all-time, 59 repeat.
- repeat + up-regime sec fwd21: **+1.79%** (n=55, hit 0.60) — mid-pack,
  below all-sector repeat-up mean +2.26% and far below BANK +5.49% /
  CONMAT +5.20% / CONS +4.10%.
- first-time (non-repeat) cluster in up regime: **−0.50%** (n=77) —
  TRANS clusters without recurrence carry no sector-level edge.
- Today's members RCL/PRM are `sector_laggard` with TRANS sec_rank
  16/17 — they fail the OPS-2601 top-tercile-sector continuation cell
  on sector rank alone, independent of stock mom6.

Dead-cat reversion leg remains REJECTED (`set-daily-gainer-ls`,
OPS-2638) per the parent report; today's dead_cat names (STPI, VNG,
AMATA) don't change that.

## Files changed

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — appended
  "TRANS addendum" section.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — added
  `trans_clusters` block with the per-regime/per-repeat stats.

Commit: `67ffddf7d58` on `dispatch/20261222-220431-recurring-set-anomaly-detected`.

## How to verify

- `git show 67ffddf7d58` — addendum + JSON block.
- Recompute: filter `cluster_days` in the JSON where
  `sector == "TRANS"`, group by `repeat`/`regime_up`, mean of
  `sec_fwd21_pct` — matches the table above.

## spec_coverage

- item: "Evaluate whether the recurring sector-momfit-cluster pattern carries forward-return edge net of 0.15%/leg; close with verdict if already adjudicated."
  status: done
  note: Pattern already adjudicated by set-anomaly-sector-bank eval (no new edge, regime-gated); added TRANS-specific per-sector evidence and closed.
- item: "If the pattern already has a verdict (e.g. dead-cat reversion REJECTED), say so and close."
  status: done
  note: Parent verdict cited; dead-cat leg stays rejected; TRANS addendum records close recommendation.

lessons:
- The sector-momfit-cluster eval JSON's `cluster_days` rows carry per-day `sector`/`repeat`/`regime_up`/`sec_fwd21_pct` — per-sector addenda for sibling anomaly cards are a ~20-line pandas-free cut, no rerun needed.
- Sibling anomaly cards (BANK/FOOD/TRANS) all fire the same R1 rule; the first card to merge the eval moots the rest — check `docs/reports/set-sector-momfit-cluster-*.md` before re-running event studies.
