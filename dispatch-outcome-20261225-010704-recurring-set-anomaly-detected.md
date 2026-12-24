# Dispatch outcome — set-anomaly-sector-fin (OPS-3237)

## What was done

The recurring R1 `sector-momfit-cluster` anomaly (3 momentum-fit FIN
gainers across 2 runs since 2026-12-17, regime FLAT) was already covered
by the parent eval `set-sector-momfit-cluster-2026-12-22` (card
`set-anomaly-sector-bank`, commit dd181e00a4b). Following the sibling-card
pattern (TRANS/PROP/COMM/FOOD/BANK all resolved the same way), I added a
FIN per-sector addendum:

- `docs/reports/set-sector-momfit-cluster-2026-12-22.json` — new
  `fin_clusters` block (240 FIN cluster-days all-time, 119 repeat), same
  schema as `trans_clusters`/`prop_clusters`/`comm_clusters`.
- `docs/reports/set-sector-momfit-cluster-2026-12-22.md` — new "FIN
  addendum" section with the regime-split table and verdict.

## Result / verdict

**Close — already adjudicated, and FIN is the weakest sector cut yet.**

| event | regime | n | sec fwd21 mean | hit>0 |
|---|---|---|---|---|
| cluster | up | 105 | +1.13% | 0.41 |
| cluster | dn | 16 | −6.24% | 0.25 |
| repeat | up | 114 | +0.48% | 0.41 |
| repeat | dn | 5 | −3.94% | 0.20 |

vs all-sector repeat-up mean +2.26% (BANK +5.49%, CONS +4.10%, PROP
+2.93%). FIN sits at sec_rank 17/17 (weakest sector, sec_mom12 −4.4%) —
the R1 recurrence rule is firing on the sector least likely to continue.
Today's two big FIN pops (BYDH +32%, FNS +30%) are `dead_cat` with
mom6<0, NOT the momfit cluster members; the dead-cat reversion leg stays
REJECTED (`set-daily-gainer-ls`, OPS-2638). Regime FLAT (SET mom6 −7.6%)
gates every sim variant to zero positions regardless. No registry change.

## How to verify

- `git show b2a44e4580e` — the addendum commit on
  `dispatch/20261225-010704-recurring-set-anomaly-detected`.
- `python3 -c "import json; print(json.load(open('docs/reports/set-sector-momfit-cluster-2026-12-22.json'))['fin_clusters'])"`
- MD: tail of `docs/reports/set-sector-momfit-cluster-2026-12-22.md`.

spec_coverage:
  - item: "Evaluate whether the recurring sector-momfit-cluster FIN pattern carries forward-return edge net of 0.15%/leg"
    status: done
    note: "Per-sector cut of the existing cluster_days eval (no rerun needed); FIN repeat-up +0.48% vs +2.26% all-sector — below baseline, no edge."
  - item: "If the pattern already has a verdict, say so and close"
    status: done
    note: "Parent eval verdict 'no new tradeable edge' applies; dead-cat leg already REJECTED (OPS-2638). Verdict recorded in MD addendum; no registry change."

lessons:
  - "sector-momfit-cluster sibling cards are pure JSON cluster_days cuts — ~20 lines of stdlib python, no pandas, no rerun; check docs/reports/set-sector-momfit-cluster-*.md for the per-sector addendum pattern first."
  - "Scan 'momentum-fit gainers' accumulate across runs — today's top-gainer list may not contain the cluster members (BYDH/FNS today are dead_cat mom6<0); reconstruct members from prior scan JSONs' top_gainers with stock_mom6m_pct>0."
  - "FIN is the weakest momfit-cluster sector (repeat-up +0.48%, dn-regime −6.24%) — if R1 keeps filing FIN cards, the recurrence rule is firing on the least-continuation sector."
