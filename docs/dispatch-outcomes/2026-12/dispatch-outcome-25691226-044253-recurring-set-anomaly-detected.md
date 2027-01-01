# Dispatch outcome — set-anomaly-sector-etron

## What was found

The recurring R1 `sector-momfit-cluster` trigger for ETRON (4
mom6>0 gainer-entries, 3 distinct symbols — SMT/KCE on 12-21,
KCE/HANA on 12-25 — across 2 runs since 2026-12-18) is a per-sector
instance of a pattern already adjudicated upstream by card
`set-anomaly-sector-bank`: `docs/reports/set-sector-momfit-cluster-2026-12-22.{md,json}`
+ `experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`.
All sibling sector cards (ENERG/TRANS/BANK/FOOD/PROP/CONS/COMM/FIN/
INSUR) closed the same way with per-sector addenda.

## What changed (commit eb7c6f52eee on dispatch branch)

- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — appended
  `etron_clusters` block (same schema as `fin_clusters`/`cons_clusters`):
  n=117 cluster-days, n_repeat=48; cell stats for sec_fwd21 by
  (repeat × regime_up); reference all-sector means; today's names.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — appended
  "ETRON addendum" section with the stats table, verdict, and
  registry note.

## ETRON cut results (sector EW fwd21)

| event | regime | n | mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 53 | +3.06% | +1.04% | 0.59 |
| cluster | dn | 14 | +2.52% | +1.73% | 0.57 |
| repeat | up | 41 | **+5.86%** | +3.70% | 0.63 |
| repeat | dn | 6 | +3.88% | +6.57% | 0.67 |

ETRON repeat-up +5.86% is the highest of any sector with n≥29
repeat-up days (BANK +5.49% n=29, CONS +4.10% n=179) and the only
adjudicated sector positive in both regimes. Trigger names are
genuine continuation (KCE mom6 +56.8, HANA +20.8, SMT +57.8);
sector rank 2/17 top tercile (sec_mom12 +93.5%).

## Verdict

**Close — already adjudicated.** The recurring-cluster signal is
sector momentum restated; the strongest sector cut belongs to the
`sector-mom12-ls` book (`candidate`), not to anomaly cards. Regime
FLAT (SET mom6 −6.7%, dual-mom long=False) so every gated sim
variant holds zero positions today. DELTA (+3.5%, mom6 −43.1) tops
today's ETRON gainers but is `dead_cat` — not a cluster member;
dead-cat reversion stays REJECTED (`set-daily-gainer-ls`,
OPS-2638). No registry change. Card comms posted.

## Verify

- `git show eb7c6f52eee` — the two report files.
- `python3 -c "import json; d=json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json')); print(d['etron_clusters'])"`
- Card `set-anomaly-sector-etron` has the outcome comms line.

spec_coverage:
  - item: "Evaluate whether the recurring sector-momfit-cluster pattern carries forward-return edge net of 0.15%/leg; close with verdict if already adjudicated"
    status: done
    note: "Pattern already adjudicated by set-sector-momfit-cluster-2026-12-22 eval (commit dd181e00a4b lineage); added ETRON per-sector cut (repeat-up sec fwd21 +5.86% n=41) and closed as already-adjudicated — edge is sector momentum (sector-mom12-ls book), not a new instrument; regime FLAT gates all sims to zero."

lessons:
  - "ETRON is the strongest sector-level cut of the R1 momfit-cluster family (repeat-up sec fwd21 +5.86%, n=41, positive in both regimes) — yet still closes as 'already adjudicated' because the edge is sector momentum, which sector-mom12-ls already carries as candidate."
  - "cluster_days rows can have sec_fwd21_pct=null near the panel end — filter Nones before computing cell stats (raw n vs valid n differ, e.g. ETRON repeat-dn 7 raw / 6 valid)."
