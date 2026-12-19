# Dispatch outcome — geopolitical-risk-phase3-event-study

## What was done

Ran the pre-registered H1–H7 event-study battery in
`experiments/geopolitical-risk-events/` exactly as frozen in HYPOTHESES.md:

- `fetch_prices.py` — 41 price files: 20 SET names from the local
  `set_pit_stocks` PIT tier + `set.csv` index, 18 US names + SPY/GSPC via
  Yahoo. CPAXT missing from PIT → Yahoo `.BK` fallback (533 rows, 2024+).
- `event_study.py --pairing exposure` — headline run: 5,901 obs.
- `battery_cars.py` (new) — all-pairs CAR layer: market-model CAR **and**
  factor-controlled CAR (`stock ~ market + Brent + USD/THB` for SET,
  `+ DXY` for US) for every event×company pair, plus 8-draw placebo per
  ticker → `data/car_all.csv`, `data/car_all_clean.csv`, `data/placebo*.csv`.
- `analyze_battery.py` (new) — 42-cell battery (6 types × 7 windows) with
  Bonferroni deflation + bootstrap placebo percentiles; H1–H7 tests on
  both CAR variants, raw and artifact-screened → `data/battery_results.json`.
- Report: `docs/reports/geopolitical-risk-event-study-2026-12-19.md` with
  WHAT-DID-NOT-WORK section.

## Verdicts (clean/artifact-screened run is primary)

- **H1 supported (weak)** — |CAR| beta≥2 5.8% vs beta≤1 3.9%, event-paired
  p=1.7e-5 (57 events), Spearman ρ=0.12 p=0.0007; survives factor controls.
  Ranks volatility, not sign.
- **H2 refuted** — exposed−peer diff +1.2% clean (raw −8% was 100% the
  PTT 10:1 split artifact on 2018-04-24).
- **H3 inconclusive (low effective n)** — direction as predicted, p>0.1.
- **H4 refuted** — defense CAR negative; tourism negative but n.s.
- **H5 inconclusive-by-construction** — no announcer field in catalog
  schema → 0 paired obs.
- **H6 supported** — SET |CAR| ~25% smaller than US (median ratio 0.87,
  p≈1e-7, survives oil+fx controls). Expected-null candidate confirmed.
- **H7 refuted** — mean CAR ≈0 all windows; m5p60 "peak" is mechanical.
- **Zero of 42 battery cells survives the Bonferroni bar** (best nominal
  p≈0.028 → p_bonf≈1.0).

## Key finding beyond hypotheses

`set_pit_stocks` is **split-unadjusted** — splits print as ~−2.3 log
returns and contaminated 45/4,914 event×ticker pairs; the entire raw
sanctions "signal" was one artifact. Screened via |daily log ret|>0.6,
disclosed in the report (not silently patched). Gaps carded:
**OPS-2672 `geopolitical-risk-phase21-catalog-repair`** (PIT adjustment,
CPAXT coverage, accident attribution field, channel vocabulary, cluster-ids).

## How to verify

```
cd experiments/geopolitical-risk-events
python3 analyze_battery.py   # needs data/car_all*.csv + placebo*.csv (already generated)
```
Report: `docs/reports/geopolitical-risk-event-study-2026-12-19.md`.
Card comms carry the headline verdicts.

lessons:
- set_pit_stocks (chaba-data gold-thb-usd-causality) is NOT split-adjusted — always screen |daily log ret|>0.6 before event-study CARs on SET names.
- Event-study "signals" can be 100% price-feed artifacts: the raw sanctions pre10 −5.6% was a single 10:1 split inside one event window; always diff raw vs artifact-screened before believing a cell.
- exposure pairing yields ZERO accident_disaster obs — catalog schema lacks firm attribution; check pairing coverage per event type before assuming a hypothesis is testable.
- H1's claim is about |CAR| not signed CAR — testing signed CAR gives a false null; implement hypothesis operationalization literally.
