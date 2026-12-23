# Industry-linkage wave-2 — downstream fit-out chain — 2026-12-15

Card: `industry-linkage-wave-2-downstream-chain-b6825e` (OPS-2459)
Tony directive 2026-12-14: *"what about suppliers and material
producing? electrical/computer/IT for follow up business after
construction?"* — extends wave-1
(`industry-linkage-2026-12-14`, OPS-2446: 24 clusters / 483 pairs,
developer->construction DEAD, corrected arrows materials/banks->
developers).

Machine-readable data: `industry-linkage-wave2-2026-12-15.json`
(generator: `experiments/gold-thb-usd-causality/research/
industry_linkage_wave2.py` — same machinery as `industry_linkage.py`:
partial-corr of L_ret[t] vs F_ret[t+k] controlling outcome-window SET
return + follower 3m momentum, Newey-West t, strict spec adds follower
contemporaneous return, BH-FDR q=0.10, volatility-matched-random
discriminating test, 0.15%/unit cost check).

## Headline answer

**The downstream fit-out chain is dead at group level — under BOTH
membership conventions.** `construction -> fitout_mep` (the literal
"after construction" chain) shows partial corr **+0.064** (p=0.36,
lag-1) and +0.031 (lag-2) in ever-mode; `property_dev -> fitout_mep`
+0.075; `fitout_mep -> {electrical_dist, it_dist, interior_mat,
home_retail}` all |pc| <= 0.12 with p > 0.09. Matched-null pctiles
0.38-0.86 — indistinguishable from random pairs. The groups co-move
(contemporaneous corr 0.28-0.54); they do not sequence.

**`conmat -> construction` direct: DEAD, confirmed at finer
granularity.** Wave-1 all-pairs pc=+0.054 (p=0.56); wave-2 re-cut
conmat (minus interior finishes) gives pc=+0.11-0.12 (p=0.06-0.24
depending on mode) — at best marginal at lag-1, collapses under the
strict spec, contemporaneous corr ~0.6.

**The corrected wave-1 arrows DO replicate at finer granularity** —
and strengthen: `conmat -> property_dev` pc=**+0.259** (p=4e-6,
t=4.6 — the single strongest all-pairs hit, pctile 1.000 vs matched
null), `banks -> property_dev` +0.241 (p=0.0003, pctile 0.997),
`construction -> property_dev` +0.145 (p=0.047, pctile 0.916). BUT the
strict spec collapses all three (0.26->0.09, 0.24->0.05, 0.15->-0.05):
the "lead" is largely contemporaneous co-movement propagating one
step via autocorrelation — the same co-move-vs-sequence honesty caveat
as wave-1. And the all-pairs field shows `property_dev` follows MANY
unrelated groups at lag-1 (retail +0.25, food_bev +0.23, nonbank_fin
+0.20, transport_infra +0.21, health +0.19) — it is a strong generic
lag-1 follower, not specific evidence for the materials/banks
channels.

## Membership modes — why two

The downstream names are mostly small caps that rarely crack SET50/
SET100. Under wave-1's strict PIT membership gate:

| cluster | pit covered months | verdict |
|---|---|---|
| fitout_mep (EMC, DEMCO) | **0** — never simultaneously in index | UNTESTABLE under pit |
| electrical_dist (KKC, KYE, STANLY) | 6 | UNTESTABLE (<24) |
| interior_mat (DCC, TOA, Q-CON) | 5 | UNTESTABLE (<24) |
| it_dist (9 names) | 263 | testable |
| home_retail (4 names) | 186 | testable |

So `pit` mode = wave-1 identical (documented absence is itself a
finding: the SET50/100 PIT universe barely contains the downstream
chain). `ever` mode = sensitivity: any ever-index-member symbol with
a live price counts (the price universe IS the ever-SET50/100 member
set incl. delisted names — "all historical index members", not all
SET). Mild tilt: stocks contribute in months they were not index
members. **Every downstream verdict below is reported for ever-mode
(the only mode that can test them); pit-mode confirms the same
verdicts wherever both modes have coverage.**

## Wave-2 cluster map

| cluster | members | covered mo (ever) | note |
|---|---|---|---|
| **fitout_mep** | EMC, DEMCO | 240 | carved from CONS. EMC = M&E systems + interior fit-out (emc.co.th, SET factsheet); DEMCO = M&E + electrical engineering contracting (demco.co.th). n=2 — thin by construction. |
| **electrical_dist** | KKC, KYE, STANLY | 263 | electrical supply chain: KKC Kulthorn Kirby (electrical wholesale), KYE Kang Yong Electric (wire/cable), STANLY Thai Stanley Electric (switchgear — wave-1 had it in `auto`). KKC data ends 2024-07; KYE+STANLY carry the tail. |
| **it_dist** | COM7, JMART, BIG, RS, FORTH, SYNEX, JTS, LOXLEY, JAS | 263 | computer/IT distribution & retail. COM7 was `retail` in wave-1; FORTH/SYNEX/JTS/JAS were `tech_dist`. SAMART/SAMTEL/SKY/GST/TWZ/CSL stay in `tech_dist` remainder (telecom equipment/services, not computer distribution). |
| **interior_mat** | DCC, TOA, Q-CON | 263 | interior finishes materials from CONMAT: DCC ceramic tile, TOA paint/coatings, Q-CON construction chemicals. conmat keeps cement/asphalt/polymer/steel-service. |
| **home_retail** | DOHOME, HMPRO, MRDIYT, GLOBAL | 208 | home-improvement retail — the post-construction consumer channel (were `retail`). MRDIYT listed 2025-11 (~10mo, contributes recently only). GLOBAL needed an IDX-collision fix (sr.IDX treats "GLOBAL" as an index ticker; the file is the stock). |
| kept | banks, property_dev, construction (−EMC/DEMCO), conmat (−DCC/TOA/Q-CON), + all other wave-1 groups | — | conmat re-cut is the "finer granularity" for the corrected-arrow test. |

## Per-pair verdicts — downstream chains (ever mode, n≈207-261 mo)

| pair (L->F) | channel | contemp | pc lag1 | pc lag1 strict | pc lag2 | pc lag2 strict | pctile vs matched null | verdict |
|---|---|---|---|---|---|---|---|---|
| construction -> fitout_mep | main works -> fit-out/MEP follow-on | 0.474 | +0.064 (p=.36) | +0.038 | +0.031 | +0.038 | 0.667 | **DEAD** — no sequence |
| conmat -> construction | materials -> builder (direct) | 0.597 | +0.121 (p=.061) | +0.093 | +0.060 | +0.034 | 0.857 | **DEAD/marginal** — lag-1 only, strict-weak |
| fitout_mep -> electrical_dist | MEP pulls electrical supplies | 0.331 | +0.113 (p=.14) | +0.088 | +0.029 | +0.013 | 0.821 | weak — inconclusive |
| fitout_mep -> it_dist | fit-out pulls computer/IT | 0.435 | +0.048 (p=.47) | +0.016 | +0.095 | +0.075 | 0.497 | **DEAD** |
| fitout_mep -> interior_mat | fit-out pulls finishes | 0.284 | +0.117 (p=.095) | +0.122 | -0.011 | -0.027 | 0.825 | weak lag-1 only |
| fitout_mep -> home_retail | channel pulls home-improve. retail | 0.399 | +0.029 (p=.69) | +0.034 | +0.124 (p=.13) | +0.081 | 0.384 | **DEAD** |
| property_dev -> fitout_mep | developer contracts fit-out direct | 0.542 | +0.075 (p=.41) | +0.045 | -0.037 | -0.037 | 0.718 | **DEAD** |
| property_dev -> home_retail | handovers -> home-improve. spend | 0.659 | -0.028 (p=.74) | -0.027 | +0.060 | -0.022 | 0.140 | **DEAD** |

pit-mode cross-check (where testable): `conmat->construction`
pit pc=+0.111 (p=.24) — same verdict; `property_dev->home_retail`
pit pc1=-0.126, pc2=+0.089 — dead both modes.

## Corrected wave-1 arrows at finer granularity

| pair | wave-1 pc1 | wave-2 pit pc1 | wave-2 ever pc1 | ever strict | ever pctile | verdict |
|---|---|---|---|---|---|---|
| conmat -> property_dev | +0.182 (p=.004) | +0.202 (p=.002) | **+0.259 (p=4e-6, t=4.6)** | +0.093 | 1.000 | **REPLICATES — strongest pair in the study** |
| banks -> property_dev | +0.231 (p=.003) | +0.231 (p=.003) | +0.241 (p=0.0003, t=3.6) | +0.052 | 0.997 | **REPLICATES** |
| construction -> property_dev | +0.187 (p=.019) | +0.187 (p=.019) | +0.145 (p=.047) | -0.051 | 0.916 | replicates, weaker |

Honesty caveats that survive replication: (a) strict-spec collapse —
the lead is mostly co-movement + autocorrelation, not clean sequence;
(b) `property_dev` is a generic lag-1 follower (5+ unrelated groups
lead it at FDR-significant pc) — the channel is not specific;
(c) lag-2 is dead for all three — the "different pace" 2-month horizon
Tony's theory needs does not exist here either.

## All-pairs screen (ever mode, 930 pairs, BH-FDR q=0.10)

- lag-1: **13** significant; lag-2: **4** significant.
- Top lag-1 hits: `conmat->property_dev` (0.259), `retail->auto`
  (0.241), `retail->property_dev` (0.254), `banks->property_dev`
  (0.241), `agri->electrical_dist` (0.220, p=0.0004).
- Top lag-2 hit: `packaging->interior_mat` (0.147, p<0.0001).
- **Curiosities, not chains:** `agri->electrical_dist` and
  `packaging->interior_mat` are
  FDR-significant but economically implausible and sit on thin groups
  (agri n=3 members ever-mode; packaging n~3-4) — read as factor
  artifacts unless a mechanism is named. The `X->property_dev` cluster
  of hits is the generic-follower artifact noted above.

## Discriminating test (wave-2 targeted set vs vol-matched random)

| mode | wave-2 mean pc lag1 | null mean | emp p | lag2 emp p |
|---|---|---|---|---|
| pit (5 testable pairs) | +0.121 | +0.032 | **0.023** | 0.419 |
| ever (11 pairs) | +0.108 | +0.046 | **0.003** | 0.269 |

The aggregate is significant at lag-1 — **but decomposed honestly it is
the three corrected-arrow replicates carrying it** (pctiles 0.92-1.00).
The 8 downstream-chain pairs sit at pctiles 0.14-0.86 — the downstream
half of Tony's question contributes nothing beyond chance. Lag-2
("different pace") is null in both modes.

## Costs

Sign-rule (long F next month iff L_ret[t]>0, net 0.15%/unit) ever-mode
edges vs always-long-F: `conmat->property_dev` **+0.71%/mo, t=3.36**;
`banks->property_dev` +0.49%/mo t=2.58; `construction->property_dev`
+0.40%/mo t=2.46; `construction->fitout_mep` +0.80%/mo t=2.19;
`property_dev->fitout_mep` +0.69%/mo t=2.19. The fitout_mep "edges"
appear on pc~0.06 pairs — pure beta-timing artifact (wave-1's exact
caveat). The property_dev cells have real pc but the strict-spec
collapse says the predictability is contemporaneous, and group vol
~8%/mo makes 0.4-0.7%/mo edges fragile to the pair-selection degrees
of freedom. **No cost-viable tradeable edge claimed** — consistent
with wave-1.

## Bottom line for Tony's question

- *"suppliers and material producing after construction"* — at SET
  group level, **no detectable sequence**: builders, fit-out/MEP,
  electrical/IT distribution and interior materials co-move with the
  construction cycle but do not trail it by 1-3 months in monthly
  prices. If the follow-up-business effect is real, it lives below
  group resolution (stock-level order books, SET filings) or inside
  quarters, not months.
- The one robust survivor remains the **reverse arrow**: materials
  and banks lead property developers at lag-1 (conmat strongest at
  +0.26). For OPS-2449 contract-intel, `conmat->property_dev` and
  `banks->property_dev` are the candidate event-matching pairs —
  earnings/order events rather than price lead-lag.
- Structural finding worth keeping: **the SET50/100 PIT universe does
  not contain the downstream chain** — fitout_mep/electrical_dist/
  interior_mat need ever-member membership (or a wider SET roster)
  to be measurable at all. Any future wave should source full-SET
  (not just SET100) membership or industry classifications.

## Caveats

- `ever` membership tilt: stocks count in months they were not index
  members — bounded (universe is still ever-SET50/100 incl.
  delisted), disclosed, and the pit-mode cross-check agrees wherever
  both modes have coverage.
- fitout_mep n=2 members (EMC+DEMCO), electrical_dist n=3,
  interior_mat n=3 — thin clusters; estimates fragile, disclosed.
- Sector/business classification is a current snapshot applied
  uniformly across history — businesses may have pivoted.
- STPI (steel fabrication) and BJCHI left in `construction`;
  PLE/SOLAR (power/solar infra) likewise — conservative, documented.
- Group monthly vol 7-13%; pc~0.1 predictability is economically
  marginal vs 0.15% cost even before honesty discounts.

## Reproduce

```
cd experiments/gold-thb-usd-causality
# data (gitignored) pulled from tony-dell exec checkout:
#   set.csv, set_constituents_pit.csv, set_pit_sectors.csv,
#   set_pit_stocks/  ->  data/
uv venv .venv --python 3.12 && uv pip install pandas numpy scipy
.venv/bin/python research/industry_linkage_wave2.py --data data \
    --out docs/reports --prefix industry-linkage-wave2-2026-12-15
```
