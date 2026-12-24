# Dispatch outcome — set-anomaly-sector-comm (2026-12-24)

## What was found

Recurring anomaly R1 (`sector-momfit-cluster`, COMM x3 mom6>0 gainers
across 3 runs since 2026-12-17 — SINGER 12-21, MIDA 12-23, CRC 12-24)
is the **same adjudicated pattern** as the sibling BANK/TRANS/FOOD/
ENERG/INSUR/PROP anomaly cards. The parent eval
`docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`
(`experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`)
already returned **"no new tradeable edge — close"**: cluster
conditioning adds only +0.3–0.9pp fwd21 over the OPS-2601 baselines,
only in up regimes, and today's regime is FLAT (SET mom6 −7.6%) so all
gated variants hold zero positions.

COMM is **weaker than the parent average**: per-sector cut of
`cluster_days` (n=258 COMM cluster-days, 105 repeat) gives repeat-up
sec fwd21 mean **+0.19%** vs the +2.26% all-sector repeat-up baseline,
and first-time cluster-up +1.32% vs +1.87%. The recurrence conditioning
that helps BANK/PROP actively fails for COMM. Today's members are all
`sector_laggard` at COMM sec_rank 13/17 (fail the OPS-2601
top-tercile-sector continuation cell) and their ~+2% daily pops sit
under the eval's +3% cluster-day floor — the trigger likely never maps
to an eval event at all.

## What changed

Added a **COMM addendum** to the existing report (no new eval run —
the per-sector cut is a filter of `cluster_days`, per the harvested
pitfall note):

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new
  "COMM addendum" section with the regime-split table and verdict.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `comm_clusters` block mirroring `trans_clusters`/`prop_clusters`
  structure (cells keyed `repeat=<bool>_up=<bool>`).

The dead-cat/reversion leg remains **REJECTED**
(`set-daily-gainer-ls`, OPS-2638: borrow coverage ~47% < 50% bar).
No registry change.

## Verify

- `git show` on this branch: only the two report files changed.
- `python3 -c "import json; d=json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json')); print(d['comm_clusters'])"`

spec_coverage:
  - item: "Suggested eval: extend OPS-2601 event-study machinery to this recurring pattern — does the clustered sector or dominant phenotype carry forward-return edge net of 0.15%/leg?"
    status: done
    note: "Pattern already adjudicated by set-sector-momfit-cluster-2026-12-22 eval (verdict: no new tradeable edge); added COMM per-sector addendum showing the sector is below baseline."
  - item: "If the pattern already has a verdict (e.g. dead-cat reversion REJECTED 2026-12-18), say so and close"
    status: done
    note: "Verdict cited in addendum: parent eval close + set-daily-gainer-ls REJECTED (OPS-2638); no registry change."

lessons:
  - COMM is the first sibling sector where repeat-cluster conditioning *underperforms* the all-sector baseline (+0.19% vs +2.26% up-regime) — the R1 rule's recurrence signal is sector-dependent, not universal.
  - Scan "gainers" at ~+2% never reach the eval's ≥+3% cluster-day floor — small-pop recurrence triggers (COMM/SINGER/MIDA/CRC) produce anomaly cards with no corresponding eval events.
