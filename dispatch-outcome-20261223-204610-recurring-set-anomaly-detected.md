# Dispatch outcome — set-anomaly-sector-prop (2026-12-23)

## What was found

The recurring R1 `sector-momfit-cluster` anomaly for PROP (3 momentum-fit
gainers across 2 runs since 2026-12-16) is a **sibling trigger of an
already-adjudicated pattern**. The OPS-2601 event-study eval
(`research/set_sector_momfit_cluster_eval.py`, report
`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`, commit
dd181e00a4b) already answered the suggested eval question for ALL
sectors: cluster conditioning adds only a modest increment over the
OPS-2601 continuation baseline, it exists only in up regimes, and the
gated single-leg sim is in-sample/overlapping-event — verdict "no new
tradeable edge". Sibling cards BANK/TRANS/FOOD already closed the same
way; today's scan also fired ENERG and INSUR (separate cards).

## What changed

Per the TRANS-addendum precedent, I cut the PROP per-sector stats out of
the existing eval JSON (no rerun needed — `cluster_days` rows carry
`sector`/`repeat`/`regime_up`/`sec_fwd21_pct`):

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new "PROP
  addendum" section (606 PROP cluster-days all-time, 419 repeat — one
  of the largest sector samples).
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `prop_clusters` block mirroring `trans_clusters`.

PROP numbers (sector EW fwd21, regime-split): repeat-up **+2.93%** (n=403,
hit 0.58) vs all-sector repeat-up +2.26% — above mean, below the
standouts (BANK +5.49%, CONMAT +5.20%, CONS +4.10%). Non-repeat up only
+1.51% (below the +1.87% cluster mean), so recurrence conditioning does
the work. Today's member MJD is `sector_laggard` phenotype, PROP
sec_rank 12/17, and regime is FLAT (SET mom6 −8.4%) → every gated sim
variant holds zero positions. **Verdict: close — already adjudicated. No
registry change.**

## How to verify

- `git show e64c1d30d1e` — the two report files.
- PROP table in the addendum section of the .md; raw cells in JSON
  `prop_clusters`.

spec_coverage:
  - item: "Suggested eval: does the clustered sector / dominant phenotype carry forward-return edge net of 0.15%/leg?"
    status: done
    note: "Already answered by merged set-sector-momfit-cluster-2026-12-22 eval (no incremental edge; up-regime only; FLAT regime = zero positions). PROP-specific cut added as addendum — repeat-up +2.93% vs +2.26% all-sector mean, still regime-gated and in-sample."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Verdict recorded in report addendum: close — already adjudicated; no registry change (set-daily-gainer-ls stays reject, sector-mom12-ls stays candidate)."

lessons:
  - "R1 sector-momfit-cluster fires one card per sector per scan; the per-sector addendum is a ~20-line pandas-free cut of the eval JSON's cluster_days — no rerun, no new script."
  - "PROP is the largest cluster sample (606 days) and repeat-up +2.93% beats the all-sector mean — strongest sibling so far, but still below BANK/CONMAT/CONS and regime-gated; 'above average' is not a new edge."
