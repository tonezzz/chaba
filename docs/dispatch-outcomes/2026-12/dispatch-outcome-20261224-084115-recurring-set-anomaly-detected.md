# Dispatch outcome — set-anomaly-sector-insur (attempt 2)

## What happened

Attempt 1 finished cleanly but its merge conflicted on
`docs/reports/set-sector-momfit-cluster-2026-12-22.md` — three sibling
sector anomaly cards (TRANS/ENERG/PROP) were all appending per-sector
addenda to the same file concurrently. Tony answered
"resolve — let devin resolve the conflict and land it".

This run: master already carries the TRANS and ENERG addenda (the PROP
addendum commit `e64c1d30d1e` still sits on its own dispatch branch
`dispatch/20261223-204610-recurring-set-anomaly-detected`, not yet
merged). I appended an **INSUR addendum** to the same report — a
per-sector cut of the eval JSON's `cluster_days` rows, no rerun needed.

## INSUR finding

- 9 cluster-days all-time — the **thinnest** sector in the panel
  (next-rarest PETRO 11; PROP 606, ENERG 573).
- **Zero repeat-cluster-days ever** — the only sector with none. The
  scan's "3 momentum-fit gainers across 3 runs since 2026-12-16" is
  top-25-list membership noise (no magnitude floor), not the eval's
  ≥3-name/≥+3%/7-day-repeat pattern.
- Up-regime sector fwd21: n=8, mean +1.99%, **median +0.00%**,
  hit>0 0.38 — mean carried by two events (+12.42%, +3.40%); five of
  nine events print exactly 0.00%.
- Today's tape fails the tradeable cells twice: THRE's INSUR sector is
  bottom-tercile by sector momentum (sec_rank 15/17 — same failure mode
  as TRANS 16/17), and regime is FLAT (SET mom6 −8.4%) so every gated
  variant holds zero positions.

**Verdict: close — already adjudicated, weaker than siblings.** Parent
eval stands: no new tradeable edge; anomaly-scan R1 measures sector
momentum already covered by the `sector-mom12-ls` candidate ledger. No
registry change.

## Files changed

- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — appended
  "INSUR addendum — card `set-anomaly-sector-insur` (2026-12-24)"
  section (+34 lines).

## How to verify

- `git show` the dispatch branch commit; the addendum is the last
  section of the report.
- Reproduce the cut:
  `python3 -c "import json;d=json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json'));print([r for r in d['cluster_days'] if r['sector']=='INSUR'])"`
- Card comms on `set-anomaly-sector-insur` carry the same summary.

## Note for merge-sweep

If the PROP dispatch branch merges first, this file will conflict again
(expected — both append at EOF). Resolution: keep all addenda, order
TRANS → ENERG → PROP → INSUR (or any order; each is self-contained).

spec_coverage:
  - item: "Evaluate whether the recurring sector-momfit-cluster anomaly carries forward-return edge net of 0.15%/leg (extend OPS-2601 machinery)"
    status: done
    note: "Parent eval already ran the machinery (set_sector_momfit_cluster_eval.py, merged dd181e00a4b); this dispatch added the INSUR per-sector cut from cluster_days — verdict: no edge, close."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Parent eval verdict 'no new tradeable edge' applies; INSUR is weaker than all siblings (n=9, n_repeat=0, median fwd21 0). Reported on card comms; card left for dispatcher to move to review."

lessons:
  - Sibling sector anomaly cards all append addenda to the SAME report file — expect an EOF append conflict whenever two dispatch branches merge close together; resolution is trivial (keep all sections).
  - INSUR is the rarest momfit-cluster sector in the SET panel: 9 cluster-days ever, zero repeats — scan-level R1 recurrences in tiny sectors are list-membership artifacts, not eval-level cluster repeats.
  - The eval JSON's cluster_days rows are sufficient for per-sector addenda (sector, repeat, regime_up, sec_fwd21_pct) — no pandas/rerun needed.
