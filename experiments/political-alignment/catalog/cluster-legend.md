# Cluster legend — political-alignment pilot (INTERNAL / RESEARCH ONLY)

Card: political-alignment-classification-pilot-58f810. Date: 2026-12-19.

Neutral labels `cluster-1` / `cluster-2` are used in all committed
outputs. This file is the only place side names appear. Political
classification in Thailand is legally sensitive — keep this file and
`docs/reports/political-alignment-2026-12-19.md` in-repo, never publish.

## What the clusters actually are (read before using the names)

The dominant structure in the reaction matrix is a **single bipolar
"political-event sensitivity" axis**, not a clean two-camp alignment:
the two cluster-mean zCAR vectors correlate **−0.93**. cluster-2 tends
to rally on political events where cluster-1 sells off, and vice
versa. The pro-Thaksin vs establishment contrast is weak
(|alignment_score| cluster means ≈ 0.15 z). Treat the side names below
as *provisional, hypothesis-level* — the regime-rotation test found
no forward-return edge (see report).

## Provisional naming

- **cluster-1** (39 names): higher mean alignment score (+0.15) under
  the event-benefit tags → provisionally "reform/populist-leaning".
  Sector texture: property (8), transport/logistics (5), energy (6).
  Notables: AOT, PTTEP, DELTA, HANA, KCE, CPN, BANPU, TISCO, BTS,
  TU, BCP, CENTEL, SIRI, SPALI, AMATA, LH, AP, RCL, ERW, SAMART,
  PSL, SAT. (HMPRO has the largest positive alignment score overall
  but sits in cluster-2 — score and cluster are different axes.)
- **cluster-2** (41 names): lower score (−0.15) → provisionally
  "establishment-leaning". Sector texture: banking (7),
  communications (5), construction materials (5). Notables: KBANK,
  SCB, BBL, KTB, TRUE, TOP, MINT, BH, CPF, KKP, BJC, PTT, SCC,
  SCCC, ADVANC, TCAP, CPALL, KAMART, MBK, SUPER, SINGER, CCET, KTC,
  FORTH, SVI, BWG, DCC, TPIPL, PTL, ROJNA, BCH, BAY. See
  results/clusters.csv for the authoritative list.
- **unclustered-watch** (15 names): liquid names listed after
  2007 (GULF, TTB, GPSC, IVL, MTC, BGRIM, PTTGC, WHA, JMART, DOHOME,
  BEM, AWC, OR, TIDLOR, SAWAD) — CARs computed, excluded from
  clustering (insufficient early-event coverage).

## Cross-checks already run

- Ownership (groups.yaml controller_type): NO clean separation —
  both clusters mix family_conglomerate / state / founder /
  widely_held. cluster-2 holds the only royal_establishment members
  (2). See results/ownership_crosstab.csv.
- Reported alignments (political-exposure.yaml): thin coverage; GULF
  (reported pro-Thaksin) scores +0.12 — direction consistent but weak.
- Regime rotation: winning-side basket did NOT outperform forward
  3-12m (sign test p ≥ 0.375). Clusters are descriptive, not (yet) a
  trading signal.
