# Dispatch outcome — set-anomaly-sector-insur (2026-12-23)

## What was found

Recurring anomaly R1 (`sector-momfit-cluster`, INSUR x3 mom6>0 gainers
across 3 runs since 2026-12-16) is the **same adjudicated pattern** as
the sibling BANK/TRANS/FOOD anomaly cards. The parent eval
`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`
(`experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`)
already returned **"no new tradeable edge — close"**: cluster
conditioning adds only +0.3–0.9pp fwd21 over the OPS-2601 baselines,
only in up regimes, and today's regime is FLAT (SET mom6 −8.4%) so all
gated variants hold zero positions.

## What changed

Added an **INSUR addendum** to the existing report (no new eval run —
the per-sector cut is a ~20-line filter of `cluster_days`, per the
harvested pitfall note):

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new
  "INSUR addendum" section: n=9 INSUR cluster-days all-time, **0
  repeat cluster-days** (INSUR clusters never recur within the 7-day
  rule in ~20y of panel); up-regime non-repeat sec fwd21 mean +1.99%
  but median +0.00%, hit>0 0.38 — no reliable drift. Today's trigger
  THRE is `sector_laggard` at INSUR sec_rank 15/17 — fails the
  OPS-2601 top-tercile-sector continuation cell. Verdict: close, no
  registry change.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `insur_clusters` block mirroring `trans_clusters` structure.

The dead-cat/reversion leg remains **REJECTED** (set-daily-gainer-ls,
OPS-2638: borrow coverage ~47% < 50% bar). No registry change needed.

## Verify

- `git show` on this branch: only the two report files changed.
- `python3 -c "import json; d=json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json')); print(d['insur_clusters'])"`

spec_coverage:
  - item: "Suggested eval: extend OPS-2601 event-study machinery to this recurring pattern; if already adjudicated, say so and close"
    status: done
    note: "Pattern already adjudicated by set-sector-momfit-cluster-2026-12-22 eval (verdict: no new tradeable edge); added INSUR per-sector addendum and closed."

lessons:
  - Sector-momfit-cluster anomaly cards are all the same R1 rule — extend the single cluster eval report with a per-sector addendum (filter `cluster_days` by sector) instead of re-running the event study.
  - INSUR has zero repeat cluster-days in the 20y panel — some sectors fire the scan's run-cadence recurrence without ever satisfying the eval's 7-day cluster-day repeat rule; check `n_repeat` before expecting a recurrence cell.
