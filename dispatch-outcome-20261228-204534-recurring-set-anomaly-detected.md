# Dispatch outcome — set-anomaly-sector-auto (OPS-3577)

Recurring SET anomaly R1 `sector-momfit-cluster` fired for sector AUTO:
3 mom6>0 gainer-entries (2 distinct symbols) across 3 runs since
2026-12-21. Regime FLAT (SET mom6 −6.7%), dual-mom long=False.

## What was done

Reconstructed the trigger members from the committed scan JSONs
(`docs/reports/set-anomaly-scan-2026-12-{21..28}.json` `top_gainers`):

- AH (AAPICO HITECH) +1.6% mom6 +13.6 on 12-22; +2.88% mom6 +13.4 on
  12-23 — `sector_laggard`, AUTO sec_rank=None/17 both days.
- TRU (THAI RUNG UNION CAR) +2.12% mom6 +1.0 on 12-28 —
  `sector_laggard`, unranked sector.
- Today's headline AUTO name NEX (+2.5%, mom6 −18.8 `dead_cat`) is NOT
  a cluster member.

Cut the AUTO per-sector stats from
`docs/reports/set-sector-momfit-cluster-2026-12-22.json` `cluster_days`
(sector EW fwd21, same method as the BANK/TRANS/ENERG/INSUR/PROP/COMM/
FIN/CONS/ETRON sibling addenda):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 17 | +1.69% | +0.00% | 0.18 |
| cluster | dn | 4 | −2.52% | +0.00% | 0.00 |
| repeat | up | 6 | +8.70% | +8.75% | 0.83 |
| repeat | dn | 0 | — | — | — |

AUTO is thin-history: 27 cluster-days all-time, and the +8.70%
repeat-up mean is 5-of-6 events in Aug–Oct 2009 (the 6th, 2020-11-26,
prints 0.00%). Last AUTO cluster day in panel: 2022-11-25 — 4+ years
ago. All today's pops (+1.6/+2.9/+2.1%) are under the eval's +3%
cluster-day floor; the sector is unranked (sec_mom12 None), so members
fail the OPS-2601 top-tercile continuation cell regardless.

## Result / verdict

**Close — already adjudicated, weakest-evidence tier.** The parent
eval's "no new tradeable edge" verdict applies; R1 is measuring
run-to-run gainer-list overlap (mostly the same stock AH twice), not a
tradeable cluster. No registry change: `set-daily-gainer-ls` stays
`reject` (dead-cat reversion REJECTED, OPS-2638), `sector-mom12-ls`
stays `candidate`. Same conclusion as all nine sibling sector cards.

Deliverable: AUTO addendum appended to
`docs/reports/set-sector-momfit-cluster-2026-12-22.md` (committed in
this worktree).

## How to verify

- `git show` the worktree commit; read the "AUTO addendum" section at
  the end of `docs/reports/set-sector-momfit-cluster-2026-12-22.md`.
- Reproduce the cut: filter `cluster_days` in
  `docs/reports/set-sector-momfit-cluster-2026-12-22.json` for
  `sector=="AUTO"` and group by `repeat`/`regime_up` on
  `sec_fwd21_pct`.
- Members: grep `"sector": "AUTO"` across
  `docs/reports/set-anomaly-scan-2026-12-*.json` `top_gainers`.

spec_coverage:
  - item: "Evaluate whether the recurring sector-momfit-cluster pattern carries forward-return edge net of 0.15%/leg (extend OPS-2601 machinery)"
    status: done
    note: "Per-sector AUTO cut of the existing OPS-2601 cluster_days eval (net-cost machinery already applied upstream); no rerun needed per established sibling-card method."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Parent eval verdict 'no new tradeable edge' applies; AUTO addendum verdict = close, already adjudicated. Dead-cat reversion stays REJECTED (OPS-2638)."

lessons:
  - "AUTO cluster-days are the thinnest tier: n=27 all-time, only 6 repeat, last event 2022-11-25 — headline repeat-up +8.70% is 5 events from Aug–Oct 2009; check event-date clustering before quoting sector means."
  - "R1 AUTO trigger = AH twice + TRU once, all pops <+3% and sector unranked (sec_mom12 None) — scan list-membership noise, not eval-level cluster days."
