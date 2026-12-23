# Thai Political Protest / Unrest — Event Study (OPS-2699)

Pre-registered hypotheses. Catalog: `catalog/events.jsonl` (15 episodes,
2006–2021, dates verified against Wikipedia/Reuters/BBC/Nation timelines
2026-12-19). Analysis: `analyze.py` (index-level + sector-basket CARs vs
placebo distribution). Data: `data/set.csv` index + `data/set_pit_stocks`
+ `data/set_pit_sectors.csv` from the gold-thb-usd-causality PIT store
on tony-dell.

## Catalog scope

Major protest *episodes*, one row per escalation anchor (onset or climax),
not every rally. Clustered events within an episode are flagged in `note`.
Severity: 3 = coup/peak-violence/airport seizure, 2 = mass rally/occupation
onset, 1 = smaller wave onset.

Coverage gap (disclosed): minor/localized actions (2022+ sporadic protests,
Move Forward dissolution Aug 2024 — already in geopolitical-risk-events
catalog as political_tension) are excluded. n=15 is small; treat results as
descriptive + placebo-percentile, not powered t-tests.

## Hypotheses

- **H1 (index V-shape / no permanent damage):** SET index shows negative
  CAR into event day0 and partial recovery by m5p20. Prediction: day0 mean
  CAR < 0; m5p20 mean CAR ≥ −2×|day0| (i.e., recovers most of the drop).
- **H2 (severity scaling):** severity-3 events (coup/crackdown/airport
  seizure) have larger |day0| CAR than severity-1/2. Prediction: monotone
  in severity (n too small for formal test — report means).
- **H3 (sector asymmetry — tourism/transport):** airport-seizure-type
  events (THP-0004) hit TOURISM/TRANS/aviation names harder than index;
  banks/financials relatively insulated. Prediction: TOURISM+TRANS
  m5p20 CAR < index CAR − 3pp on the airport event.
- **H4 (protests ≠ crashes —Thai discount):** unlike geopolitical hot
  conflicts, domestic protests are "priced in" — markets have seen 15+
  episodes; prediction: day0 mean |CAR| < 5% even for sev-3, and m5p60
  mean CAR ≈ 0 (no drift either way).
- **H5 (repeat-episode diminishing):** 2020-21 youth-movement events show
  smaller |CAR| than 2006-2014 episodes (market desensitization).
  Prediction: |day0 CAR| youth-era < |day0 CAR| PAD/UDD era.

## Kill criteria

- If day0 CARs are ~0 across all events (protests fully ignored), H1/H2
  die and the catalog becomes a placebo-only asset.
- If no event shows |CAR| > 2σ_placebo, conclude Thai protests are
  non-events for daily-bar strategies — close card with negative result.

## Method notes

- CAR = sum of daily log returns over window (index: raw; sector baskets:
  excess vs SET index), anchored on first SET trading day ≥ event date.
- Placebo: all trading days ≥60d from every event date; bootstrap 10k
  resamples of n=15 placebo days → distribution of window means; report
  percentile of observed event mean.
- Overlapping windows across clustered events inflate n — dedup cut
  (episode-onset only: THP-0001/0002→keep 0002? NO — keep both but flag;
  sensitivity: drop THP-0006,0008,0012,0015 clustered-with anchors).
