# Dispatch outcome — geopolitical-risk-phase2-catalog-build

Card: `geopolitical-risk-phase2-catalog-build` (OPS-2655). Worktree:
`dispatch-wt-25691219-121911-per-experiments-geopolitical-r`, branch
`dispatch/25691219-121911-per-experiments-geopolitical-r`. One commit
`90e4636dd04` — no push, no deploy, no event-study runs (Phase 3 per
card constraint).

## What was built (all under `experiments/geopolitical-risk-events/`)

### 1. CATALOG — `catalog/events.jsonl` — 138 events, 2015-03-26 → 2026-11-03

Per-type counts (all ≥ rubric minimums for H2/H3/H4; accident +
sovereign are thinnest — flagged in SOURCE-REVIEW.md):

| type | n | sev>=2 |
|---|---|---|
| trade_tax_wall | 35 | 33 |
| political_tension | 27 | 24 |
| hot_conflict | 25 | 25 |
| sanctions_export_controls | 24 | 24 |
| accident_disaster | 15 | 12 |
| sovereign_stress | 12 | 12 |

Severity distribution: sev1=8, sev2=84, sev3=46. 55 records carry
`clustered-with` confound notes, 3 carry `surprise` flags
(Soleimani, Abqaiq, 2026 Iran strikes). Every record has id
GEO-NNNN, date, type, severity, geography{country,region}, sectors,
countries_exposed, title, source_url, catalog_id, note — schema per
RUBRIC-GEO.md. File is date-sorted; append-mostly.

Source mix: ~90 Wikipedia article URLs (all verified to resolve via
enwiki API — 12 initially-bad titles corrected to canonical articles),
14 wire/official URLs for 2026 events still unfolding (Guardian
2026 timeline, padhaku, CFR trade-deals tracker + knives-edge,
Reuters SCOTUS ruling, JPM CFG book, Fitch Bolivia, Reuters
Mozambique/Senegal). 2026 coverage includes: SCOTUS IEEPA ruling
(02-20), Section 122 tariffs (02-24), US/Israel strikes on Iran +
Khamenei killed + Hormuz closure (02-28), Mojtaba succession (03-08),
ceasefire/blockade/Islamabad Memorandum/collapse (04-07→07-08),
Bolivia peg end (06-26), mineral tariffs (08-19), midterms (11-03).

`catalog/SOURCE-REVIEW.md` — quarterly review checklist per the
GDELT/ACLED/OFAC-BIS/gazette/wire hierarchy + honest v1 limitations.

### 2. EXPOSURE MATRIX — `exposure-matrix.yaml` (schema v2) — 38 names

20 SET + 18 US, all 5 pilot names carried forward. New pre-registered
`sectors:` field per name (needed for H4): defense LMT/RTX/NOC/BA,
tourism AOT/BH/MINT/CPN/CCL/MAR, airlines UAL/AAL, plus energy,
utilities, semiconductors, tech_hardware, autos, retail, financials,
commodities, agriculture, logistics, industrials, telecom.

Verification: pilot percentages were memory estimates and WRONG —
re-verified against filings: PTT FY2025 Thailand revenue is 55.3%
(not ~88%), CPALL domestic 93.5% (not 84%), AOT ~99% TH (all six
airports). `conf:` labels per field: `verified-2026-12` (3 names,
re-pulled this session), `filing-cited` (standard 10-K Item 7 / SET
One Report geographic disclosures), `estimate` (order-of-magnitude,
flagged for Phase-3 re-check). exposure-pilot.yaml marked SUPERSEDED.

### 3. PRICES — `fetch_prices.py` + `event_study.py`

SET daily source decided: **local `set_pit_stocks/<T>.csv`** — the
same siamchart PIT store the sector-mom12 ledger / set-sector-paper
uses (`~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/`,
295 names, through 2026-12-18). Yahoo `<T>.BK` is the fallback.
**^SET.BK index**: Yahoo returns ~1 row (verified) — primary source
is the local `set.csv` index bars (2000→2026-12-18); US names via
Yahoo like tech-shock; SPY + ^GSPC benchmarks always fetched.

Full fetch smoke test: **41/41 OK** — 20 SET (19 PIT + CPAXT via
.BK fallback), 18 US Yahoo, SPY/^GSPC/^SET.BK benchmarks. CSVs land
in `data/{set,us}_prices/` (gitignored).

`event_study.py` — per-exchange market model: SET names vs ^SET.BK
on SET calendar, US vs SPY; same windows as tech-shock
(pre10/day0/m1p1/m5p1/m5p5/m5p20/m5p60, est [-60,-11]);
`--pairing exposure` matches companies via exposure_channels
`TYPE:SCOPE` + geography fallback for political_tension/
sovereign_stress; `--pairing all` for placebo. Pairing smoke-tested
(not a study run): 117/138 events pair ≥1 company; zeros are 15
accident_disaster (need manual announcer mapping — H5 design), 3
sovereign_stress in countries with no matrix names (LB/ZM/GH —
correct), 3 political_tension likewise, 1 min-tax event. **Not run
per card constraint.**

## How to verify

- `wc -l experiments/geopolitical-risk-events/catalog/events.jsonl`
  → 138; stats script in outcome above.
- `python3 -c "import yaml;print(len(yaml.safe_load(open('experiments/geopolitical-risk-events/exposure-matrix.yaml'))['companies']))"` → 38.
- `cd experiments/geopolitical-risk-events && python3 fetch_prices.py --only PTT TSLA` → cached/OK (needs the chaba-data PIT store on tony-dell; `--set-pit-dir`/`--set-index` overridable).
- `python3 event_study.py --help` → usage; do NOT run full study until Phase 3 card.

## Notes for Phase 3

- `accident_disaster` events carry no company attribution (rubric
  rule 2) — H5 needs a manual announcer map per event before running.
- `estimate`-conf exposure rows should be re-verified before H1.
- `countries_exposed` is mostly filled at catalog time; Phase 3 may
  refine it from the matrix.
- 2026 events will need source_url upgrades to canonical articles
  once they stabilize (noted in SOURCE-REVIEW.md).

lessons:
- YAML 1.1 parses bare `TRUE`/`FALSE`/`YES`/`NO` scalars as booleans — quote ticker fields like `ticker: "TRUE"` or load_names() crashes with TypeError downstream.
- Yahoo Finance `^SET.BK` index chart endpoint returns ~1 row — useless for history; the chaba-data `set.csv`/`set_pit_stocks` store is the canonical SET source (same as sector-mom12 ledger).
- enwiki titles with okina/en-dash (Haʻapai U+02BB, –) fail silently when hand-encoded — verify titles via `action=query&redirects=1` API batch, not guesses.
- `revenue_geography` composite keys (KH_LA_CN, ASIA_EX_TH) need token splitting + an ISO-2 whitelist before country matching — naive `[A-Z]{2}` regex catches "EX"/"AS".
