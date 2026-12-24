# Dispatch outcome — industry-linkage wave-2 downstream chain (OPS-2459)

Card: `industry-linkage-wave-2-downstream-chain-b6825e` — Tony directive
2026-12-14: suppliers/material producing, electrical/computer/IT for
follow-up business after construction. Extends OPS-2446 wave-1.

## What was done

- Pulled the wave-1 dataset from the tony-dell exec checkout into the
  worktree's gitignored `experiments/gold-thb-usd-causality/data/`
  (set.csv, set_constituents_pit.csv, set_pit_sectors.csv,
  set_pit_stocks/ 295 files) and built a local `.venv` (pandas/numpy/
  scipy, same versions as tony-dell).
- Wrote `experiments/gold-thb-usd-causality/research/
  industry_linkage_wave2.py`: wave-1 `econ_group()` mapping +
  symbol-level `WAVE2_GROUP` overrides carving out 5 new clusters —
  fitout_mep {EMC,DEMCO}, electrical_dist {KKC,KYE,STANLY},
  it_dist {COM7,JMART,BIG,RS,FORTH,SYNEX,JTS,LOXLEY,JAS},
  interior_mat {DCC,TOA,Q-CON}, home_retail {DOHOME,HMPRO,MRDIYT,
  GLOBAL} — then re-ran the identical machinery (partial-corr +
  SET/mom/contemp controls, strict spec, NW-t, BH-FDR, matched-random
  discriminating test, cost check) under TWO membership modes: `pit`
  (wave-1 identical SET50/100 gate) and `ever` (any ever-index member
  with a live price — needed because the downstream names are small
  caps that rarely crack SET100).
- Deliverables committed on `dispatch/20261215-084546-...`:
  - `docs/reports/industry-linkage-wave2-2026-12-15.{md,json}`
  - `experiments/gold-thb-usd-causality/research/industry_linkage_wave2.py`
  - `docs/ssot/jobs/experiments/2026-12-15-industry-linkage-wave2.yml`

## Result

- **Downstream chain DEAD at group level (both modes):**
  construction->fitout_mep pc=+0.064 (p=.36); property_dev->fitout_mep
  +0.075; fitout_mep->{electrical_dist,it_dist,interior_mat,
  home_retail} all |pc|<=0.12 p>.09; matched-null pctiles 0.14-0.86.
  Co-move (contemp 0.28-0.54), not sequence.
- **conmat->construction direct: DEAD confirmed** at finer conmat
  (pc~+0.11-0.12, lag-1 only).
- **Corrected wave-1 arrows replicate finer:** conmat->property_dev
  pc=+0.259 (p=4e-6, strongest pair in study, null pctile 1.000),
  banks->property_dev +0.241, construction->property_dev +0.145 —
  but strict-spec collapse (0.26->0.09) shows mostly co-movement, and
  property_dev is a generic lag-1 follower. lag-2 dead everywhere.
- **Structural finding:** strict PIT leaves fitout_mep/
  electrical_dist/interior_mat UNTESTABLE (0/6/5 covered months) —
  SET50/100 PIT universe barely contains the downstream chain; future
  waves need a wider SET roster.
- **Costs:** no cost-viable claim (best cell conmat->property_dev
  +0.71%/mo t=3.36 fails strict spec; fitout_mep "edges" are
  beta-timing artifacts).
- **OPS-2449 candidacy:** conmat->property_dev + banks->property_dev
  are the only survivors -> contract-intel event-matching.

## How to verify

```
cd experiments/gold-thb-usd-causality
.venv/bin/python research/industry_linkage_wave2.py --data data \
    --out /tmp/ilw2 --prefix industry-linkage-wave2-2026-12-15
# compare /tmp/ilw2/*.json|md with docs/reports/ copies
```
(Data is gitignored; pull from tony-dell exec checkout per the report's
Reproduce section.)

lessons:
- sr.IDX contains "GLOBAL" (an index ticker) which silently drops
  set_pit_stocks/GLOBAL.csv — the Siam Global House STOCK. Discard it
  before load_prices when the stock is wanted.
- set_constituents_pit.csv membership is semesterly (H1/H2 reviews);
  small-cap clusters can have ~0 covered months under the PIT gate —
  check group n_months before assuming a cluster is testable; an
  ever-member mode over the same price universe is the fallback.
- KKC price file ends 2024-07 (delisted); MRDIYT listed 2025-11;
  GST file starts 2026-09 — always check per-symbol date ranges before
  designing clusters.
- EMC/DEMCO are the only true fit-out/M&E names on SET (verified via
  company sites); STPI is steel fabrication and TTCL is industrial
  EPC — do not lump them into fitout_mep.
