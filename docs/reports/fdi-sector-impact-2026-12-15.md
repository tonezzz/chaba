# FDI / project-announcement sector impact — catalog + three tests (TH + US pilot)

**Date:** 2026-12-15 · **Card:** fdi-project-announcement-sector-impact-s-8a34d9
**Trigger:** Tony directive 2026-12-14 — "Thai government announces many new
foreign factories… how will this affect each market sector? How can we expand
and test it? This can expand to cover every market US, EU, China, Vietnam —
how can we expand and test systematically?"

## TL;DR

- **Catalog:** standalone JSONL event ledger
  (`experiments/fdi-sector-impact/catalog/events_{th,us}.jsonl`) under a
  written rubric (`catalog/RUBRIC.md`). Schema is the generalized
  cross-country form `{country, date, investor, home_country,
  target_sector, value, jobs, lifecycle, direction, source}` — ready to
  absorb the OPS-2449 contract-intel catalog when that card merges
  (OPS-2449 never merged; this schema was built standalone per the card's
  fallback instruction).
  - TH: **29 events** (2020-09 → 2025-11; 25 inbound / 4 outbound;
    lifecycle: 16 approved, 7 under_construction, 4 announced,
    2 commissioned). Dominated by data-center capex (14), EV/battery (4),
    smart appliances (2) — the 2024-25 FDI wave Tony asked about.
  - US pilot: **9 events** (2017 → 2024; fab/battery/EV capex announcements
    mapped to sector ETFs).
- **Event study (market model, SET index / SPY factor):** sector
  reactions are real but modest and mostly in the *post-event drift*
  windows, not day-0:
  - TH `p20` CAR: **utilities +2.83% (t=2.31, n=19)**, **estates
    (AMATA/WHA/ROJNA basket) +1.47% (t=1.11, n=19)** — the chain-ordering
    prediction (landlords/utilities first) shows the right *sign* but is
    not significant at n=19.
  - TH negatives: **construction −1.85% (t=−2.47)**, **power −2.35%
    (t=−2.27)** — counter-intuitive; likely reflects that big FDI
    announcements cluster in boom windows that mean-revert, plus
    sector-basket composition noise. Flagged, not explained away.
  - US pilot (n=9 events, 152 obs): **XLI −2.16% (t=−4.98)**,
    **XLY −5.03%**, **XLK +1.14% (t=2.53)** — industrials sold off after
    capex announcements (capex = cost, not revenue), tech modestly up.
- **Activity regression (monthly announcement count/value → next-month
  basket return, catalog window ±6m):** **null**. TH pooled
  r=−0.05 (t=−1.67, n=1050 basket-months); no basket survives |t|>2
  except noise-level fits. Announcement *activity* does not predict
  next-month sector returns at this catalog density.
- **Chain-ordering test:** part A (CAR peak horizon by chain tier) shows
  **no clean tempo ordering** — most baskets peak at the longest window
  (m5p126), i.e. drift dominates and the "estates first, consumption
  later" tempo is not resolved at n≈19/basket. Part B (monthly lead-lag,
  lags 0-6): scattered |t|≈2 peaks at unrelated lags (banks h2 t=2.26,
  logistics h0 t=−2.1, estates h5 t=−2.12) — consistent with noise across
  14 baskets × 7 lags, not a systematic chain.

**Honest bottom line:** with 29 TH events the event-study signs mostly
match Tony's chain hypothesis (estates/utilities positive, capex-heavy
industrials negative) but nothing clears significance after multiple-
testing realism, and the two higher-powered tests (activity regression,
lead-lag) are null. The binding constraint is **catalog density**, not
method — the machinery is built and reruns cheaply as the catalog grows.

## Method

`experiments/fdi-sector-impact/` (Python, pandas/numpy/pyyaml venv):

- **Prices:** TH — siamchart EOD zip archives (full history 1975→,
  `fetch_set_archive.py`; `SET` index row + sector-stock panels).
  US — Yahoo chart API adjclose for 11 Select Sector SPDRs + SPY
  (`fetch_us_prices.py`).
- **Baskets:** `sector_map.yml` maps catalog `target_sector` → Thai
  ticker baskets by chain tier (tier0 estates, tier1 construction/
  suppliers, tier2 fit-out/power/electronics/autos, tier3
  ops/logistics/healthcare/tourism, tier4 utilities/banks/telecom).
  US: `registry/markets.yml` maps target_sector → sector ETF.
- **Event study** (`event_study.py`): market model α,β on [-60,-11] vs
  SET index (TH) / SPY (US); CAR over windows d0, p5, p20, p63, m5_0,
  m5p20, m5p63, m5p126 (pre = before announcement, m5p* = [-5,+N]).
  Basket CAR = mean of member-stock CARs (min 50% member coverage).
- **Activity regression** (`activity_regression.py`): monthly basket
  return (last-trading-day month-ends, the documented pitfall) ~
  announcement count / log1p(value) / inbound-only count, next-month
  lead. Window = catalog coverage ±6m — pre-catalog months are excluded
  because collectors were not live (they would read as false zeros).
  Pearson + Spearman + OLS slope/t per basket and pooled.
- **Chain ordering** (`chain_ordering.py`): (A) per-basket peak |mean
  CAR| window by tier; (B) basket return at t+h ~ monthly announcement
  count at t, h=0..6, same window rule.

## Results detail

Full numbers: `docs/reports/fdi-sector-impact-2026-12-15.json`;
per-event CARs: `experiments/fdi-sector-impact/data/event_study_{th,us}.csv`.

### Event study — TH (29 events, 880 obs, 3 misses)

| basket | tier | p5 | p20 | m5p20 | m5p126 |
|---|---|---|---|---|---|
| telecom | 4 | +1.95% | +6.98% (n1) | +11.05% (n1) | −23.77% (n1) |
| utilities | 4 | +1.70% t3.16 | **+2.83% t2.31** | +3.42% t2.13 | +4.35% |
| estates | 0 | +0.10% | +1.47% t1.11 | +2.10% t1.53 | +7.07% t1.47 |
| banks | 4 | +0.72% t2.65 | +0.19% | +0.12% | +6.90% t3.38 |
| construction | 1 | −0.08% | **−1.85% t−2.47** | −2.12% t−2.57 | −5.16% |
| power | 2 | −1.18% | **−2.35% t−2.27** | −2.35% | −14.50% t−2.47 |
| electronics/fitout | 2 | −0.84% | −4.58% | −6.75% | ~0% |
| autos | 2 | +0.07% | −8.79% (n2) | −5.75% (n2) | −18.75% (n2) |

By lifecycle (p20 mean): announced −3.44% (n=10), under_construction
−0.33% (n=32), commissioned −0.86% (n=13), approved −0.09% (n=55) —
raw announcements underperform; the market seems to sell the
announcement and drift on execution news.

### Event study — US pilot (9 events, 152 obs)

| ETF | p5 | p20 | m5p20 | m5p126 |
|---|---|---|---|---|
| XLK | +1.27% t3.22 | +1.14% t2.53 | +1.44% t3.47 | +0.07% |
| XLB | +0.32% | +0.34% | +1.39% | +1.81% |
| XLI | −0.68% t−2.32 | **−2.16% t−4.98** | −3.03% t−4.91 | −5.07% |
| XLY | −2.93% t−4.11 | **−5.03%** | −6.06% | −24.45% t−2.48 |

### Activity regression

TH pooled (all baskets, n=1050 basket-months, window ≈2020-03→2026-04):
count-activity r=−0.052, t=−1.67 — weak negative, not significant.
Per-basket best |t| ≈ 1.4 (construction/estates, both negative).
US pooled n=1034: r=−0.042, t=−1.35 — null. XLY count r=−0.22 t=−2.19
is the only |t|>2 cell and is one of 22 tested cells — treat as noise.

### Chain ordering

- Part A: peak |CAR| window is `m5p126` for estates, construction,
  power, banks, utilities — i.e. **the drift keeps accumulating for
  ~6 months**; tier ordering by horizon is not resolved.
- Part B: lead-lag peaks are scattered (banks h+2 t=2.26 is the only
  positive t>2; several negative t≈−2 at h0/h5). With 14 baskets × 7
  lags = 98 cells, ~5 cells at |t|>2 is exactly the noise expectation.

## Cross-country framework (deliverable 5/6)

- **Schema:** one event record per announcement:
  `{id, country, market, date, precision, investor, investor_home_country,
  direction(inbound|outbound|domestic), target_sector, value_thb,
  value_original+currency, jobs_projected, lifecycle
  (announced|approved|under_construction|commissioned|cancelled|
  scaled_back), estate/location, source{type,url}, notes}`.
  Per-market registry `registry/markets.yml`: `{market, price_source,
  benchmark, sector_map_ref, announcement_sources[], status}` — `th`
  and `us` entries live; `eu`, `cn`, `vn` are declared stubs with
  documented proxy choices (Stoxx sectors / CSI indexes / VN indexes)
  pending data-availability checks.
- **Shared harness:** `event_study.py`, `activity_regression.py`,
  `chain_ordering.py` are market-agnostic — adding a market = registry
  entry + sector_map + catalog file + price fetcher.
- **Pilot choice:** US chosen over Vietnam/China because Yahoo covers
  all 11 sector SPDRs + SPY with zero new infra; VN/CN index data
  availability unverified (documented as next step, not silently
  skipped).

## Known limitations / next steps

- **Catalog density is the binding constraint.** 29 TH events over 5
  years, hand-seeded from press releases (BOI feed unreachable).
  Scaling path: BOI promotion API/RSS when reachable, SET filing
  scraper, News RSS collector keyed to `target_sector` — all feed the
  same JSONL schema.
- Lifecycle field is populated but only 2 `commissioned` + 0 `cancelled`
  — cancellation tracking needs a follow-up collector pass.
- US catalog is announcement-type only (no lifecycle follow-through);
  EDGAR 8-K capex-disclosure mining is the systematic US source.
- TH negatives in construction/power may be composition artifacts
  (baskets mix contractors with cement/steel plays that sell off on
  input-cost news) — worth a per-ticker decomposition before quoting
  them as findings.
- Placebo control (random-date CARs, as in tech-shock-events) not yet
  added to this harness — recommended before quoting any t-stat.

## Reproduce

```bash
cd experiments/fdi-sector-impact
uv venv .venv && uv pip install pandas numpy pyyaml   # or pip
.venv/bin/python fetch_set_archive.py   # ~102MB siamchart zips -> data/
.venv/bin/python fetch_us_prices.py     # Yahoo -> data/us_prices/
.venv/bin/python event_study.py all     # -> data/es_summary_{th,us}.json
.venv/bin/python activity_regression.py all
.venv/bin/python chain_ordering.py      # TH only (US n too thin)
```
