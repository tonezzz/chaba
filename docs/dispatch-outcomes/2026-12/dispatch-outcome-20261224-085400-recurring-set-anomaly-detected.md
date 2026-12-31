# Dispatch outcome — set-anomaly-sector-prop (2026-12-24, attempt 2)

## What was found

Attempt 1's work was correct but unmergeable: it appended the PROP
addendum to `docs/reports/set-sector-momfit-cluster-2026-12-22.md`
based on a master that predated the ENERG and INSUR addenda, so
merge-sweep hit a content conflict on that file (2 commits). Tony
answered the merge-conflict request: "resolve — let devin resolve the
conflict and land it".

The underlying verdict stands: the recurring R1
`sector-momfit-cluster` anomaly for PROP (3 momentum-fit gainers
across 2 runs since 2026-12-16) is a **sibling trigger of an
already-adjudicated pattern**. The OPS-2601 event-study eval
(`research/set_sector_momfit_cluster_eval.py`, report
`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`) already
answered the suggested eval question for ALL sectors: cluster
conditioning adds only a modest increment over the OPS-2601
continuation baseline, it exists only in up regimes, and the gated
single-leg sim is in-sample/overlapping-event — verdict "no new
tradeable edge". Sibling cards BANK/TRANS/FOOD/ENERG/INSUR all closed
the same way.

## What changed (conflict resolution)

Re-applied attempt 1's content on top of current master instead of
merging the stale branch:

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — PROP
  addendum appended AFTER the ENERG and INSUR addenda (attempt 1 had
  it after TRANS; ordering only, content identical).
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` —
  `prop_clusters` block added, mirroring `trans_clusters` (master had
  no conflicting keys; ENERG/INSUR cards edited md only).

PROP numbers (sector EW fwd21, regime-split): repeat-up **+2.93%**
(n=403, hit 0.58) vs all-sector repeat-up +2.26% — above mean, below
the standouts (BANK +5.49%, CONMAT +5.20%, CONS +4.10%). Non-repeat up
only +1.51% (below the +1.87% cluster mean). Today's member MJD is
`sector_laggard` phenotype, PROP sec_rank 12/17, regime FLAT (SET
mom6 −8.4%) → every gated sim variant holds zero positions.
**Verdict: close — already adjudicated. No registry change.**

## How to verify

- `git diff origin/master` — md addendum at end of file, JSON
  `prop_clusters` key.
- PROP table in the addendum section of the .md; raw cells in JSON
  `prop_clusters` (n_cluster_days=606, n_repeat=419).

spec_coverage:
  - item: "Suggested eval: does the clustered sector / dominant phenotype carry forward-return edge net of 0.15%/leg?"
    status: done
    note: "Already answered by merged set-sector-momfit-cluster-2026-12-22 eval (no incremental edge; up-regime only; FLAT regime = zero positions). PROP-specific cut added as addendum — repeat-up +2.93% vs +2.26% all-sector mean, still regime-gated and in-sample."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Verdict recorded in report addendum: close — already adjudicated; no registry change (set-daily-gainer-ls stays reject, sector-mom12-ls stays candidate)."
  - item: "Resolve prior merge conflict and land (Tony's merge-conflict answer)"
    status: done
    note: "Re-applied PROP addendum + prop_clusters JSON block on top of master's ENERG/INSUR addenda; no overlapping edits remain, so the branch merges cleanly."

lessons:
  - "Sibling addendum cards must append to the shared report file LAST, after checking origin/master for newly merged sibling sections — appending mid-file guarantees a content conflict when two siblings land between dispatch and merge-sweep."
  - "Cheapest conflict fix for 'append-only' report addenda: re-apply your section at end-of-file on fresh master rather than merging the stale branch."
  - "R1 sector-momfit-cluster fires one card per sector per scan; the per-sector addendum is a ~20-line pandas-free cut of the eval JSON's cluster_days — no rerun, no new script."
  - "PROP is the largest cluster sample (606 days) and repeat-up +2.93% beats the all-sector mean — strongest sibling so far, but still below BANK/CONMAT/CONS and regime-gated; 'above average' is not a new edge."
