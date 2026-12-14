# Economic-linkage atlas — Thai SET groups — 2026-12-14

Card: `economic-linkage-atlas-input-output-tabl-7828e1`
Tony directive 2026-12-14: "how can we expand this test to other groups?
how can we find more groups that match this idea? web search?"
Companion to OPS-2446 (`industry-cluster-lead-lag-backtest-does-d97b7f`,
running on idc02) which tests lead-lag on theory pairs + all-pairs screen.
This atlas replaces intuition with **measured** linkages and feeds that
card's pair list.

Machine-readable artifact: `linkage-atlas-2026-12-14.json` (same dir).

## TL;DR

- **Primary source landed**: ADB Multiregional IO table 2025 (75
  economies, current prices) — Thailand domestic 35×35 block extracted,
  technical coefficients + Leontief inverse computed. This is a
  *measured* source, not intuition.
- **Strongest measured linkage**: construction materials → construction
  services (CONMAT→CONS): construction materials = **85.6%** of CONS's
  domestic intermediate inputs (I-O coeff 0.34). Krungsri independently
  cites ~60% of contractor cost as materials.
- **Best lead-lag + mechanism convergence**: CONMAT→PROP — top directed
  lead-lag in the whole 210-pair screen (+0.263, asym +0.122) AND a real
  I-O channel (materials into property development).
- **Bank↔property** is measured (financial services = 33% of PROP's
  domestic intermediates; BOT shows ฿728bn developer pre-finance +
  ฿2.7tn mortgages) but lead-lag is ~symmetric → credit-cycle
  co-movement, not clean leadership.
- **PETRO→TRANS** has the best *firm-level* disclosure channel (jet fuel
  = 31.7% of THAI's 2025 opex, spiking to 50–60% in the 2026 fuel
  crisis) but weak monthly lead-lag — fuel pass-through is fast, so the
  test may need earnings frequency.
- **Honest negatives**: several top lead-lag asymmetries (ETRON→ICT,
  TRANS→MEDIA, CONMAT→FOOD, ETRON→PROP, TOURISM→HELTH) have **no
  mechanism** — flagged as likely multiple-testing artifacts. The I-O
  table is the mechanism filter.

## Method

1. **I-O tables (primary, measured)**. NESDB/NESDC publishes Thai I-O
tables every ~5y: 2015 table is public (180 sectors); a **2021 table
(พ.ศ. 2564) was released 2026-04-12** as a 419-page PDF — not
machine-parsed here. Instead used **ADB MRIO 2025**
(`kidb.adb.org/download/mrio-file/477`, WIOD-derived, current prices,
mn USD): Thailand domestic block, 35 sectors. Computed technical
coefficients A = Z/X, input shares, and Leontief inverse L = (I−A)⁻¹.
SET's 15 usable fine groups were mapped to MRIO sectors (mapping
documented per pair in JSON; approximate — e.g. CONMAT→c10+c11+c12).
**Caveats**: domestic THA→THA block only (imports excluded —
understates PETRO, ENERG, CONMAT); 35-sector granularity collapses
BANK=FIN=INSUR into c28; COMM includes motor-vehicle trade (c19).
2. **Company disclosures**. SET One Reports do carry "major customer"
sections (verified: AAPICO Hitech — auto parts, top-3 customers ≈33% of
auto-parts revenue: Isuzu/Dana/AAT; SMT — 4 customer groups = 53% of
revenue; CTW wire & cable — 81% private-sector sales). Firm-level
sampling at scale was not feasible in-session; regulatory aggregates
used instead (BOT FI_CB_094, BOT FSR 2024) + THAI MDA.
3. **Correlation-discovery**. Reused the H4 lead-lag matrix from
`set-sector-rotation-2026-12-14.json` (263 months, 15 groups,
corr(r_i(t), r_j(t+1)); mean 0.0995 vs mechanical baseline 0.073).
Directional asymmetry X[i,j]−X[j,i] flags leadership candidates.
4. **Web validation**. Krungsri industry outlooks, BOT reports, THAI
MDA, Bangkok Post/Nation fuel-crisis coverage — used to *validate*
candidates, not discover them.

## Scored pairs (25)

`io` columns: `share` = supplier's share of buyer's *domestic*
intermediate inputs; `coeff` = baht of supplier input per baht buyer
output; `ll`/`llr` = lead-lag corr supplier→buyer / buyer→supplier;
`asym` = difference. `evidence`: io_measured = I-O coefficient;
demand_channel = final-demand/order-flow (invisible to production
I-O); inferred_corr = correlation only; *_+* = combined.

| # | pair | flow | share | coeff | ll | llr | asym | evidence | conf |
|---|------|------|-------|-------|----|----|------|----------|------|
| 1 | CONMAT→CONS | supplier→buyer | .856 | .341 | .196 | .102 | +.094 | io_measured | **high** |
| 2 | CONMAT→PROP | supplier→buyer | .058 | .014 | .263 | .141 | +.122 | io+leadlag | **high** |
| 3 | BANK→PROP | supplier→buyer | .327 | .081 | .228 | .250 | −.022 | io+BOT | **high** |
| 4 | PROP→CONS | demand→supply | .006* | — | .123 | .149 | −.026 | demand_channel | medium |
| 5 | PROP→CONMAT | demand→supply | .001* | — | .141 | .263 | −.122 | demand+leadlag | med-high |
| 6 | PETRO→TRANS | supplier→buyer | .391 | .164 | .076 | .061 | +.015 | io+disclosure | **high** |
| 7 | PETRO→ENERG | supplier→buyer | .156 | .051 | .178 | .159 | +.019 | io_measured | med-high |
| 8 | ENERG→PETRO | supplier→buyer | .174 | .040 | .159 | .178 | −.019 | io_measured | medium |
| 9 | ENERG→PROP | supplier→buyer | .171 | .042 | .190 | .117 | +.073 | io_measured | med-low |
| 10 | ENERG→TOURISM | supplier→buyer | .169 | .065 | .056 | .082 | −.026 | io_measured | med-low |
| 11 | FOOD→TOURISM | supplier→buyer | .187 | .072 | .089 | .076 | +.013 | io_measured | medium |
| 12 | COMM→TOURISM | supplier→buyer | .257 | .098 | .131 | .132 | −.001 | io_measured | med-low |
| 13 | COMM→FOOD | supplier→buyer | .234 | .141 | .109 | .131 | −.022 | io_measured | med-low |
| 14 | COMM→PETRO | supplier→buyer | .341 | .079 | .140 | .134 | +.006 | io_measured | low-med |
| 15 | CONMAT→ETRON | supplier→buyer | .533 | .220 | .201 | .087 | +.114 | io_measured | medium |
| 16 | ICT→BANK | supplier→buyer | .109 | .022 | .143 | .149 | −.006 | io_measured | low-med |
| 17 | BANK→ICT | supplier→buyer | .115 | .048 | .149 | .143 | +.006 | io_measured | low |
| 18 | PETRO→COMM | supplier→buyer | .100 | .024 | .134 | .140 | −.006 | io_measured | low-med |
| 19 | ETRON→ICT | ? | — | — | .118 | −.028 | **+.146** | inferred_corr | **low — no mechanism** |
| 20 | TRANS→MEDIA | ? | — | — | .153 | .010 | **+.143** | inferred_corr | **low — no mechanism** |
| 21 | CONMAT→FOOD | supplier→buyer | .141 | .085 | .223 | .080 | **+.143** | io+flag | low |
| 22 | ETRON→PROP | ? | — | — | .201 | .037 | **+.164** | inferred_corr | **low — no mechanism** |
| 23 | TOURISM→HELTH | ? | — | — | .100 | −.014 | **+.114** | inferred_corr | **low — no mechanism** |
| 24 | TOURISM→FOOD | demand→supply | — | — | .076 | .089 | −.013 | demand_channel | med-low |
| 25 | TOURISM→COMM | demand→supply | — | — | ~0 | ~0 | ~0 | demand_channel | low-med |

*PROP→CONS/CONMAT shares shown are the *reverse* I-O flow (CONS/CONMAT
selling to PROP = tiny) — the economic channel is order flow/demand,
not sector purchases; flagged explicitly. Note the monthly lead-lag
actually runs slightly CONS→PROP (.149 vs .123) — i.e. construction
costs/orders feed developer margins as much as demand pulls orders;
the property→construction *demand* story may show up better at
quarterly earnings frequency (OPS-2446 track 5).

## Reading the atlas

**Tier 1 — test first in OPS-2446** (measured I-O + mechanism +
non-trivial lead-lag):
`CONMAT→CONS`, `CONMAT→PROP`, `PROP→CONS` (SYNTEC thesis proper),
`PROP→CONMAT`, `PETRO→TRANS`, `BANK→PROP`.

**Tier 2 — measured but weak/ambiguous signal**: PETRO→ENERG,
ENERG→PETRO, ENERG→PROP, FOOD→TOURISM, COMM→FOOD/TOURISM,
CONMAT→ETRON, CONMAT→FOOD.

**Tier 3 — correlation-only flags, mechanism search failed**:
ETRON→ICT, TRANS→MEDIA, ETRON→PROP, TOURISM→HELTH. Keep as
*negative controls* in the all-pairs screen — if the linked-pair
distribution doesn't beat these, the theory is dead (this is exactly
OPS-2446's discriminating test).

## Cross-check vs OPS-2446 spec pairs

| OPS-2446 theory pair | Atlas verdict |
|---|---|
| property devs → construction (SYNTEC) | **Supported**: CONMAT→CONS strongest I-O; CONMAT→PROP top leadlag; PROP→CONS is demand-channel (order flow), testable |
| banks → insurers | **N/A**: INSUR dropped from usable 15 (coverage); BANK=FIN=INSUR identical at 35-sector I-O granularity — cannot separate |
| upstream energy → transport/airlines | **Supported**: PETRO→TRANS share .39, THAI fuel 31.7% opex — best disclosure channel; monthly leadlag weak → try earnings freq |
| semiconductor/electronics chain | **Partial**: CONMAT→ETRON measured (.53 share) but ETRON→ICT flag has no mechanism |
| retailers → consumer brands | **Weak**: COMM→FOOD is distribution margin, not production linkage; FOOD/consumer-brand groups mostly dropped from usable 15 |

## Gaps & next steps

- **NESDB native tables**: 2015 (180-sector, public) and 2021
  (released 2026-04, 419-page PDF) would give finer Thai-specific
  sectors than ADB's 35. A follow-up dispatch could parse the 2015
  Excel/PDF — the 180-sector detail would separate BANK/FIN/INSUR and
  steel from other metals.
- **Firm-level disclosures**: SET One Reports have "major customer"
  sections (verified pattern) — a scripted harvest of ~20 names across
  PROP/CONS/BANK/ENERG/FOOD would add the finest linkage layer.
- **Coverage**: 13 of 28 SET sectors dropped for thin PIT history —
  extending `set_pit_stocks` or relaxing `min-members` could revive
  STEEL, AUTO, PERSON, INSUR (INSUR matters for the banks→insurers
  theory pair).
- BEA native tables not pulled (moved behind interactive app); US
  cross-check used the same ADB MRIO USA block instead — consistent
  methodology, noted in JSON `meta.us_check`.

## Sources

- ADB MRIO 2025, kidb.adb.org/download/mrio-file/477 (+correspondence
  file/179); computed artifacts in `/tmp/atlas/` (tha_A/Z/L.npy,
  io_pairs_ll.csv) — regenerate via the extraction snippet in session
  or re-derive from the XLSX.
- SET Industry Group & Sector Classification (set.or.th, rev.
  2021-12-01) — group code → name mapping.
- `docs/reports/set-sector-rotation-2026-12-14.{md,json}` — H4
  lead-lag matrix + method.
- BOT FI_CB_094 Real Estate Loan Report (Q2/2025); BOT FSR 2024;
  BOT Banking Sector Quarterly Brief Q4/2024.
- Krungsri Industry Outlook: Construction Materials (Sep-2024) &
  Construction Contractor (Oct-2025) — cites I-O 2015/2010 "~60% of
  construction cost is materials".
- THAI Airways MDA FY2025 + FSSIA research note (Mar-2026);
  Bangkok Post 2026-05-23 & Nation 2026-06-11 fuel-crisis coverage.
- SET One Report examples: AAPICO Hitech AR2025 (customer
  concentration), SMT AR, CTW AR2024, Sunsweet AR2025.
- Statista "cost distribution of construction materials Thailand
  2023" (steel 23%, concrete 16%).
