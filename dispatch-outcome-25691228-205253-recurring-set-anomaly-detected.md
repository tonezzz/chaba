# Dispatch outcome — set-anomaly-sector-petro (2026-12-28)

## What was done

Recurring R1 `sector-momfit-cluster` anomaly for PETRO (3 mom6>0
gainer-entries, 3 distinct symbols, across 2 runs since 2026-12-21).
Resolved the same way as all sibling sector cards (TRANS/ENERG/INSUR/
PROP/COMM/FIN/CONS/ETRON/AUTO): appended a per-sector addendum to the
parent OPS-2601 event-study report
`docs/reports/set-sector-momfit-cluster-2026-12-22.md` — a pandas-free
cut of the committed eval JSON's `cluster_days` (no rerun needed).

## Findings

- PETRO eval history is the thinnest tier: **11 cluster-days
  all-time, exactly 1 repeat-cluster-day ever** (2010-11-03, +25.94%
  sec fwd21) — tied with INSUR (n=9) as smallest samples; next is
  AUTO n=27.
- Raw means look best-in-class (cluster-up +7.44% vs +1.87%
  cross-sector; repeat +25.94%) but rest on n<=11 with two 2010
  events carrying the mean; ex-2010 the 7 cluster days are 7/7
  positive, mean +5.34%, median +4.77% — firm but n=7 spread over
  2011/2017/2020-21/2026-03 with a 5-year drought (2021-01→2026-03).
- Zero dn-regime PETRO cluster days in the panel.
- Today's trigger members reconstructed from scan state + scan JSONs:
  GGC (12-25, +1.57%, mom6 +85.6), IVL (12-28, +1.78%, mom6 +4.1),
  PTTGC (12-28, +1.37%, mom6 +12.4) — all `continuation`, all pops
  under the eval's +3% cluster-day floor → scan-level list overlap,
  not eval-level recurrence. PETRO sec_rank 3/17 top-tercile
  (sec_mom12 +69.8%) — cleanest OPS-2601 cell-fit of any sibling,
  but that cell's edge (+2.40% vs +1.90% fwd21) is already priced
  and regime is FLAT (SET mom6 −6.7%) → all gated sims hold zero.

## Verdict

**Close — already adjudicated.** No new tradeable edge; the cluster
is sector momentum restated, already carried by `sector-mom12-ls`
(candidate). `set-daily-gainer-ls` stays `reject`. No registry
change. Deliverable: PETRO addendum section in
`docs/reports/set-sector-momfit-cluster-2026-12-22.md`
(commit 610c5bd7ea0 on dispatch branch).

## Verify

- `git show 610c5bd7ea0` — the addendum diff.
- Reproduce the cut: filter
  `docs/reports/set-sector-momfit-cluster-2026-12-22.json`
  `cluster_days` on `sector == 'PETRO'` (11 rows; 1 `repeat: true`).
- Card comms posted on `set-anomaly-sector-petro` via board-api.

spec_coverage:
  - item: "Evaluate whether the recurring PETRO sector-momfit-cluster carries forward-return edge net of 0.15%/leg; close with verdict if already adjudicated"
    status: done
    note: "Per-sector cluster_days cut appended as PETRO addendum in set-sector-momfit-cluster-2026-12-22.md; verdict close/already-adjudicated, no registry change — same resolution as all sibling sector cards."

lessons:
  - "PETRO joins INSUR/AUTO in the thinnest-history tier (n=11/9/27 cluster-days); its +7.44% cluster-up mean is two 2010 events — always check the date spread before quoting a per-sector mean."
  - "R1 'recurring' for PETRO is top-25-list overlap of +1.4-1.8% pops — under the eval's +3% floor, so it can never map to an eval cluster-day; same degenerate-trigger caveat as COMM/AUTO."
  - "Sibling sector-momfit-cluster cards remain pure JSON cluster_days cuts (~20 lines stdlib python, no pandas, no rerun) — append addendum to set-sector-momfit-cluster-2026-12-22.md and close."
