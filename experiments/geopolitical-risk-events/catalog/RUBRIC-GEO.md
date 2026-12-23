# Geopolitical risk event taxonomy — rubric v1 (OPS geo-study Phase 1)

What counts as a **geopolitical risk event**: a publicly documented,
dated occurrence where state action, conflict, disaster, or political
instability could rationally change the expected cash flows of
companies with measurable country/sector exposure — distinct from
tech-shock (company technology events) and macro prints (scheduled
FOMC/CPI). The catalog feeds event-study CAR measurement; every entry
must be verifiable to a source URL.

## Event types

| type | definition | examples | stock-moving prior |
|---|---|---|---|
| `hot_conflict` | kinetic military action: war declaration, strike, invasion, blockade, carrier deployment to flashpoint | Russia-Ukraine Feb-2022, Israel-Hamas Oct-2023, Red-Sea Houthi campaign Nov-2023 | high for exposed sectors (defense up, tourism/leisure/energy-importers down) |
| `sanctions_export_controls` | formal restrictions: OFAC SDN additions, entity-list designations, export bans, secondary-sanction threats | BIS entity list additions, OFAC Russia/ Iran designations, chip-export controls Oct-2022 | medium-high for targeted industries/countries |
| `trade_tax_wall` | tariffs, duties, VAT/excise changes, import quotas, local-content rules | US-China tariff rounds 2018-19, Thai EV import-duty cut 2024, EU CBAM phase-in | medium-high for trade-exposed names |
| `political_tension` | diplomatic incidents, elections with market relevance, coups-adjacent events, regulatory whiplash | Thailand election dissolutions, Brexit votes, Taiwan strait drills | low-medium (needs sector mapping) |
| `accident_disaster` | industrial accident, fire, spill, outage, mine/plant closure with market scale | Texas freeze Feb-2021, Japan quake/tsunami, factory fires | company-specific high, sector low |
| `sovereign_stress` | capital controls, debt distress/restructuring, currency crisis, IMF programs | Sri Lanka default 2022, Egypt pound devaluations, capital-control impositions | high for that country's firms + regional peers |

## Event record schema (JSONL, one per line)

```json
{
  "id": "GEO-NNNN",
  "date": "YYYY-MM-DD",
  "type": "hot_conflict|sanctions_export_controls|trade_tax_wall|political_tension|accident_disaster|sovereign_stress",
  "severity": 1,
  "geography": {"country": ["IL","IR"], "region": "middle_east"},
  "sectors": ["energy","airlines","tourism","defense"],
  "countries_exposed": ["TH","US"],
  "title": "one-line what happened",
  "source_url": "https://...",
  "catalog_id": "GEO-NNNN",
  "affected_firm": ["Name of primarily-affected firm(s)"],
  "affected_ticker": ["EXCH:SYM or bare matrix ticker"],
  "cluster_id": "CL-<episode-slug>",
  "note": "optional context / confound flags"
}
```

- `severity`: 1 = localized/low market impact expected; 2 = regional or
  sector-significant; 3 = systemic/global. Assigned at catalog time by
  the cataloger with a one-line justification in `note` when ≥2.
- `geography.country`: ISO-3166 alpha-2 list of countries *where the
  event occurs*, not who is affected. `countries_exposed` lists
  countries whose firms plausibly transmit it (usually derived from the
  exposure matrix, may be empty at catalog time and filled at study).
- `sectors`: controlled vocabulary — `energy, defense, tourism,
  airlines, autos, tech_hardware, semiconductors, retail,
  financials, commodities, agriculture, logistics`.
- `affected_firm` / `affected_ticker` (added Phase-2.1, card
  geopolitical-risk-phase21-catalog-repair): **required for
  `accident_disaster`** — names the firm(s) harmed so the H5
  announcer-vs-peer test can be formed; optional/empty for other types.
  `affected_firm` is free text (multiple victims allowed);
  `affected_ticker` carries machine-readable symbols — bare ticker when
  the firm is in the exposure matrix (e.g. `"PCG"`), Yahoo-style suffix
  otherwise (`"7203.T"`, `"2222.SR"`). Events with no dominant listed
  victim (multi-firm disasters, private firms, heritage assets) carry an
  explanatory `affected_firm` entry and an empty `affected_ticker` —
  that is honest coverage, not a schema violation.
- `cluster_id` (added Phase-2.1): present only on events that are
  repeated legs/rounds of the SAME underlying shock episode (tariff
  round series, sanctions package escalations, war+ceasefire pairs,
  phased policy rollouts). Unclustered events carry no field. Effective
  n for any test = count of distinct `cluster_id` values plus
  unclustered events — i.e. `n_events − Σ(len(cluster)−1)`. Do NOT use
  it to merge or drop events; it exists so dependence is computable.

## exposure_channels vocabulary (matrix side)

Channel entries are `TYPE:SCOPE` where TYPE is an event type and SCOPE
matches event `sectors`, geography countries, `countries_exposed`, or a
title token (see `event_study.scope_matches`). `accident_disaster` was
added to the vocabulary in Phase-2.1 — scopes reuse the catalog sector
vocabulary only (`tourism`, `airlines`, `energy`, `logistics`, `retail`,
`tech_hardware`, `commodities`, `financials`, `autos`, `agriculture`,
`defense`, `semiconductors`); regulated utilities use `energy` because
that is the catalog sector disaster events assign to grid/power events.
Accident pairing has two legs: the attributed announcer pairs via
`affected_ticker`, and sector-vulnerable names pair via
`accident_disaster:*` channels — H5 separates the two.

## Inclusion rules

1. **Public, dated, verifiable** — event date known to the day (or
   announced-date for scheduled policy); `source_url` mandatory.
   Scheduled future events (election dates, tariff effective dates) are
   cataloged at *announcement*, not effective date.
2. **Exogenous to the firm** — the event must not be caused by the
   measured company (accidents count only when plant-level and
   company-attributable; wars/sanctions/tariffs are exogenous by
   construction).
3. **Measurable transmission expected** — at least one pilot-matrix
   company or sector has a documented exposure channel; pure
   pageantry with no plausible channel is excluded.
4. **Dedup/confound flags** — events within 5 trading days of a larger
   same-type event get `note: "clustered-with GEO-NNNN"` AND a shared
   `cluster_id` when they are legs of the same shock episode (see schema
   above); overlapping type clusters (sanctions + tariff same week) are
   kept but flagged — the study reports them separately, never silently
   merged. Same-day cross-type coincidences that are NOT the same shock
   (e.g. a Turkey sanction and a China tariff on one date) get the note
   flag but separate/no `cluster_id`.
5. **Both directions welcome** — negative AND positive transmission
   events count (sanctions relief, ceasefires, trade deals).

## Source hierarchy (Phase 2 build)

1. **GDELT** (free, global): primary discovery — geo/theme/tone
   metadata, 2015+; query per type with tone<-5 or theme filters.
2. **ACLED**: conflict-event ground truth for `hot_conflict` /
   `political_tension` (battles, explosions, protests).
3. **OFAC SDN / BIS Entity List diffs**: `sanctions_export_controls`
   — diff the lists quarterly, each addition batch = one event.
4. **Government notices**: tariff/excise notifications (US Federal
   Register, Thai Royal Gazette, EU Official Journal) for
   `trade_tax_wall`.
5. Wire services for `accident_disaster` / `sovereign_stress` where
   GDELT recall is thin.

## Known limitations (honest)

- **Anticipation is mandatory**: wars and sanctions are telegraphed —
  the pre-window [-10,-1] is not optional; day-0-only measurement will
  understate. Some events (invasions) have near-zero un-anticipated
  component — flagged `surprise: true` when the attack was not
  pre-signaled by mobilization reporting ≥72h prior.
- **Small-n per type**: expect <20 usable events per type over
  2015-2026; per-type conclusions will be low-power — report confidence
  intervals, not point verdicts.
- **Confounding**: geopolitical events cluster with macro moves
  (oil, USD/THB, risk-off). The market-model CAR controls market beta
  but NOT factor co-movement — results must be read against the
  placebo/random-pair controls from the tech-shock machinery.
- **Thailand transmission likely weak** (tech-shock precedent: SET
  beta to US tech news was small). H6 tests this honestly — a null is
  a finding, not a failure.
