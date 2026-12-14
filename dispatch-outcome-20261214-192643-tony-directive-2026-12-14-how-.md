# Dispatch outcome — economic-linkage-atlas (2026-12-14)

## What was done

Built the LINKAGE ATLAS for the 15 usable Thai SET fine groups
(BANK COMM CONMAT CONS ENERG ETRON FIN FOOD HELTH ICT MEDIA PETRO PROP
TOURISM TRANS), companion to OPS-2446 (industry-cluster lead-lag
backtest, running on idc02).

**Primary measured source landed**: ADB Multiregional IO table 2025
(kidb.adb.org/download/mrio-file/477, ~97MB XLSX, WIOD-derived, current
prices, mn USD). Extracted the Thailand domestic 35×35 block (and the
USA block for cross-checks), computed technical coefficients A=Z/X,
input shares, and the Leontief inverse. NESDB native tables noted but
not parsed: 2015 public (180 sectors), 2021 released 2026-04-12 as a
419-page PDF — flagged as follow-up for finer sector separation
(BANK/FIN/INSUR collapse to one MRIO sector c28).

**Method**: mapped SET groups → MRIO sectors (documented, approximate),
scored all 210 directed pairs by input share + direct coefficient,
merged with the existing H4 lead-lag matrix
(docs/reports/set-sector-rotation-2026-12-14.json), then web-validated
mechanisms (Krungsri outlooks, BOT FI_CB_094/FSR, THAI Airways MDA,
Bangkok Post/Nation fuel-crisis coverage, SET One Report customer-
concentration examples).

## Result

- **25 scored group pairs** in the atlas (>=15 required), each with
  transmission channel, evidence tier (io_measured / demand_channel /
  inferred_corr / regulatory), confidence, and citations.
- **Tier 1 for OPS-2446**: CONMAT→CONS (85.6% of CONS domestic
  intermediates — strongest measured pair), CONMAT→PROP (top lead-lag
  +0.263 with real I-O channel — the property-cycle pair), PROP→CONS
  (SYNTEC demand-channel, testable), PROP→CONMAT, PETRO→TRANS (jet
  fuel 31.7% of airline opex), BANK→PROP (BOT THB 728bn developer
  pre-finance).
- **Honest negatives flagged**: ETRON→ICT, TRANS→MEDIA, ETRON→PROP,
  TOURISM→HELTH, CONMAT→FOOD — top lead-lag asymmetries with NO
  mechanism; recommended as negative controls in OPS-2446's
  discriminating test.
- Cross-check vs OPS-2446 spec pairs documented in the report
  (property→construction supported; banks→insurers N/A at 35-sector
  granularity; energy→transport supported; electronics chain partial;
  retailers→consumer brands weak).

## Deliverables

- `docs/reports/linkage-atlas-2026-12-14.md` — methodology, scored-pair
  table, tiering, OPS-2446 cross-check, gaps, sources.
- `docs/reports/linkage-atlas-2026-12-14.json` — 25 pairs with all
  metrics + meta/caveats.
- `docs/reports/linkage-atlas-2026-12-14-allpairs.csv` — all 210
  directed pairs scored (supplier,buyer,io_coeff,input_share_dom,
  leontief_avg,leadlag,leadlag_rev,asym).
- Lesson filed: `lesson-dc6756160f70` (set-linkage-atlas-io-tables).
- Commit: `c1f11dac48c` on dispatch branch (not pushed).

## How to verify

- `python3 -c "import json; d=json.load(open('docs/reports/linkage-atlas-2026-12-14.json')); print(len(d['pairs']))"` → 25
- Re-derive I-O numbers: download
  `https://kidb.adb.org/download/mrio-file/477` (ADB MRIO 2025 xlsx);
  THA rows/cols identified by country code; output = row sums over use
  columns (TOTAL row contains formulas).
- US cross-check numbers in JSON `meta.us_check` (e.g. US
  materials→construction share 0.187 vs TH 0.856).

## Caveats disclosed in report

Domestic THA→THA block only (imports excluded — understates PETRO/
ENERG/CONMAT); 35-sector granularity; approximate group mapping;
demand-side channels invisible to production I-O; monthly PROP→CONS
lead-lag actually runs slightly CONS→PROP — demand-pull story may need
quarterly earnings frequency.

lessons:
- ADB MRIO xlsx (kidb.adb.org/download/mrio-file/<id>) is the easiest
  machine-readable I-O source: 75 countries x 35 sectors + 5 FD cols;
  TOTAL row holds =SUM formulas — compute gross output as row sums over
  use columns instead.
- NESDC Thai I-O native tables lag (~5y cadence): 2015 public, 2021
  only as 419-page PDF (Apr-2026) — ADB MRIO is the practical measured
  source until someone parses the PDF.
- At 35-sector granularity BANK/FIN/INSUR are one sector (c28) —
  finer theories need the NESDB 180-sector table.
- Demand-side linkages (property→construction orders, tourism→F&B
  spend) do not appear in production I-O blocks — score them
  separately as demand_channel, don't force-fit into I-O coefficients.
- uv run --with openpyxl/pandas works on hosts without pip — used for
  the 97MB MRIO parse on this dispatch host.
