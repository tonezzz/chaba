# Dispatch outcome — set-anomaly-sector-cons (2026-12-25)

## What was done

R1 `sector-momfit-cluster` fired for CONS (3 mom6>0 gainers across 3 runs
since 2026-12-17). Following the established sibling-card pattern
(BANK/TRANS/ENERG/INSUR/PROP/COMM/FIN), appended a per-sector CONS
addendum to the parent eval:

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new "CONS
  addendum" section with the cluster_days cut (n=300 CONS cluster-days,
  181 repeat).
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `cons_clusters` block mirroring `fin_clusters` schema.

## Findings

- CONS is the best-conditioned sector cut yet: repeat-up sector EW
  fwd21 **+4.10%** (n=179, median +3.70%, hit 0.62) vs +2.26%
  cross-sector repeat-up mean — second only to BANK (+5.49%). First-time
  cluster-up +1.43% is below the +1.87% all-sector mean; the edge lives
  in the recurrence cell R1 measures.
- The trigger is degenerate: all 3 "members" are the **same stock** —
  SOLAR +3.1% (12-22), +9.4% (12-23), +11.4% (12-24), mom6 climbing
  37.5→45.8→69.6. `eval_anomalies()` counts gainer-entries, not
  distinct symbols, so one runner re-qualifying daily satisfies n>=3.
- Other CONS names today (TRC, ITD) are `dead_cat` mom6<0 — not cluster
  members; dead-cat reversion stays REJECTED
  (`set-daily-gainer-ls`, OPS-2638).
- Regime FLAT (SET mom6 −7.6%) gates every sim variant to zero positions;
  even the +4.10% sector-level edge is already carried by
  `sector-mom12-ls` (candidate). R1 adds no instrument beyond it.

**Verdict: close — already adjudicated.** No registry change.

## Follow-up filed

- `set-anomaly-scan-r1-distinct-symbols` (OPS-3265, queued): R1 should
  count distinct symbols per sector-window (require ≥2 names) so a
  single-name repeat can't file sector-cluster cards.

## How to verify

- `python3 -c "import json;json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json'))"`
- Read the "CONS addendum" section at the end of
  `docs/reports/set-sector-momfit-cluster-2026-12-22.md`.
- Card comms on `set-anomaly-sector-cons` summarize the same.

spec_coverage:
  - item: "Evaluate whether the clustered sector or dominant phenotype carries forward-return edge net of 0.15%/leg (extend OPS-2601 event-study machinery)"
    status: done
    note: "Parent eval already built (set_sector_momfit_cluster_eval.py, merged dd181e00a4b); this dispatch added the CONS per-sector cut — repeat-up +4.10% sector-level, gated FLAT so no tradeable leg; verdict close-already-adjudicated, same as all 7 sibling sectors."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Verdict recorded in report addendum + card comms: close, no registry change; sector-mom12-ls stays candidate, set-daily-gainer-ls stays reject."

lessons:
  - "R1 cluster members are NOT always in today's top-25 — reconstruct from the scan state file ($DATA_DIR/gold-thb-usd-causality/data/set_anomaly_scan/state.json 'runs[].gainers'), which only retains ~3 runs; for older windows the per-run report JSONs' top_gainers suffice."
  - "cluster_days 'repeat' counts overlapping cluster-days, and R1's n counts gainer-entries — a single stock repeating across runs inflates both; check distinct symbols before treating a cluster as diversified."
  - "Sibling sector-momfit-cluster addenda are ~40 lines of md + a JSON block cut by ~30 lines of stdlib python over cluster_days; reference numbers (cluster_up n=2710 mean +1.87, repeat_up n=1505 mean +2.26) are pooled over BOTH repeat states — cluster_up = all up-regime days."
