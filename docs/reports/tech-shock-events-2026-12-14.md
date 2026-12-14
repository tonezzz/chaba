# Technology-shock event study — catalog v1 + first results (OPS-2490)

**Date:** 2026-12-14 · **Card:** technology-shock-event-study-catalog-pro-28b3f5
**Trigger:** Tony directive — "like the new printed TV from TCL, how will this
change related stock values? how can we search for cases like this and
backtesting it? how can we expand our search and collect data incrementally?
catalog what we found, update wiki and run evaluation/benchmark on them?"

## TL;DR

- **Catalog:** 96 technology-shock events (2016–2026) seeded in
  `experiments/tech-shock-events/catalog/events.jsonl` under a written rubric
  (`catalog/RUBRIC.md`). Classes: `first_commercial_milestone` (44),
  `new_category_launch` (27), `mass_production_start` (18),
  `patent_breakthrough` (4), `incremental_refresh` (3 control cases).
- **Headline finding (US):** technology announcements show a **significant
  pre-event run-up (+1.9% CAR over [-10,-1] vs ~0% placebo)** — the market
  anticipates them — and announcers then **significantly underperform over
  [-5,+20] (-4.0% mean CAR, t=-2.4, p=0.018)**: classic sell-the-news.
  **Same-space peers significantly outperform (+3.3%, t=2.5, p=0.014)** —
  the category-validation effect. Documented suppliers of the NEW tech are
  flat at this granularity.
- **Thai angle (first pass):** no robust transmission detected — SET
  electronics basket (DELTA/HANA/KCE/COM7) shows median ≈ 0 around global
  electronics events; the negative mean is driven by the Oct–Dec 2020
  small-cap crash cluster, not event linkage. The I/O-weighted
  linkage-atlas machinery (OPS-2446/2459) remains the better instrument.
- **The TCL printed-TV case is cataloged end-to-end:** prototype Jan 2020
  (EV-0013) → QD-OLED first public CES Jan 2022 (EV-0024) → full inkjet-
  printed OLED panel family SID 2025 (EV-0079) → CES 2026 automotive/mobile
  extension (EV-0087, incremental control).

## Method

Standard market-model event study (`experiments/tech-shock-events/`):

- Event day `t0` = first US trading day ≥ catalog date (SPY calendar).
- α,β estimated on [-60,-11] trading days vs SPY; AR = r_stock − (α+β·r_SPY)
  on log returns of Yahoo adjclose; CAR = ΣAR over windows
  `pre10[-10,-1] day0[0,0] m1p1[-1,1] m5p1[-5,1] m5p5[-5,5] m5p20[-5,20] m5p60[-5,60]`.
- Roles: `announcer | peer | supplier | competitor | customer | partner`.
- **Placebo control:** 8 random event-free dates per ticker (±40d excluded
  around every catalog event) — same estimation/CAR pipeline.
- **Honesty:** 369 event×ticker observations from 96 events; 28 misses
  (delisted tickers VZIO/FSR/NKLA/UDC gone from Yahoo, pre-IPO windows,
  non-US announcers without tickers). Full miss list in `data/summary.json`.

## Results (US)

Mean CAR% by role, window `m5p20` (real vs placebo mean −1.64%):

| role | n | mean CAR | vs placebo | t / p |
|---|---|---|---|---|
| announcer | 75 | **−3.98%** | −2.3pp worse | t=−2.42, p=0.018 |
| peer | 215 | **+3.34%** | +5.0pp better | t=+2.47, p=0.014 |
| supplier | 55 | +0.46% | ~flat | — |
| competitor | 11 | +10.86% | tiny n, outlier-driven | — |
| partner | 8 | +1.73% | tiny n | — |
| customer | 5 | −4.12% | tiny n | — |

All-obs pooled: real m5p20 mean **+1.51%** vs placebo **−1.64%**
(|CAR|>2% share ~88% both — dispersion is normal; the *mean* shifts).

Pre-event leakage check: `pre10` real mean **+1.90%** vs placebo **−0.01%** —
announcements are anticipated; part of the "impact" is already in the price
before t0. `day0` shows no spike (−0.30% vs −0.21% placebo).

Robustness: announcer underperformance holds pre-2023 (−5.9%) and 2023+
(−2.7%), and ex-TSLA/NVDA (−3.3%). It is NOT a mega-cap artifact.

Class × role (m5p20 mean CAR%): peers gain most in `new_category_launch`
(+3.8%) and `first_commercial_milestone` (+2.2%); `patent_breakthrough`
peers +13.3% but n is tiny. `incremental_refresh` cells are n≤1 — the
control group is too small to benchmark yet (see expansion loop).

### Notable event reads

- **EV-0028 Symbotic/Walmart (May 2022):** announcer CAR +43.6% — largest
  positive; automation-at-scale validation.
- **EV-0076 NVDA Rubin roadmap (Mar 2025):** +18.7%; **EV-0067 INTC Lunar
  Lake:** +18.2%; **EV-0071 GOOG Willow:** +14.3%.
- **EV-0037 ASTS BlueWalker-3:** −52.7% (post-SPAC hype unwind);
  **EV-0093 TSLA Cybercab reveal:** −46.6% (market rejected the timeline);
  **EV-0015 TSLA Battery Day:** −28.9% (4680 promises underdelivered).

## Thai transmission (SET electronics: DELTA, HANA, KCE, COM7)

US/Europe-timed announcements → first SET trading day *after* event date;
market model vs SET index (`data/set.csv`); basket = equal-weight.

| subset | n events | m5p20 mean | m5p20 median |
|---|---|---|---|
| electronics-relevant events | 45 | −3.26% | −0.25% |
| other events | 51 | +1.53% | +2.52% |
| placebo dates | — | +1.21% | — |

The mean gap is **outlier-driven** (Oct–Dec 2020 cluster: Lucid −38%, M1
−37%, PS5 −35%, iPhone 12 −33% — SET small-cap electronics crashed in that
window regardless of event). Medians ≈ 0. Per-name m5p20 means on
electronics events: KCE −4.6%, COM7 −4.3%, HANA −3.7%, DELTA −0.4% — all
within the names' normal daily noise (|CAR|>2% on ~90% of windows even at
placebo dates).

**Verdict:** no detectable *average* transmission from global tech events
to SET electronics at event-study resolution. This does NOT disprove
linkage — daily CARs on 4 volatile small caps lack power; the documented
channel is sector-level (display/panel content per I/O tables) and
longer-horizon. Next step is the linkage-atlas treatment, not more events.

## Honest difficulties (as predicted by the spec)

1. **Breakthrough labeling is subjective** — rubric + `first_of_kind` flag +
   `incremental_refresh` control cases; two-classifier agreement is a v2
   task (single rater here — flagged).
2. **Supply-chain mapping is labor-intensive** — firm-level supplier/
   competitor roles only where documented (Vision Pro→Sony/Lumentum/Corning,
   NACS→CHPT/EVGO, Merge→ETH miners); else sector-level only.
3. **Event windows are noisy** — confirmed empirically: +1.9% pre-event
   drift means announcement-date CARs understate total impact; windows are
   reported including `pre10` for exactly this reason.
4. **Non-US announcers** — TCL, Samsung, Huawei, DeepSeek, Ethereum, xAI
   have no US ticker; cataloged anyway because affected US names are
   measurable (announcer CAR skipped, peers measured).
5. **Survivorship/delisting** — VZIO (Walmart acquisition), FSR/NKLA
   (bankruptcy) gone from Yahoo; misses logged, not silently dropped.

## Phase 3 — the expansion loop (design)

The catalog is an append-only JSONL ledger; each batch re-runs
`fetch_prices.py` (cached, resumable) → `event_study.py` →
`thai_transmission.py` → `placebo.py` — the expanding-window revalidation
pattern from OPS-2448.

**Proposed quarterly job** (`docs/ssot/jobs/experiments/2026-12-14-tech-shock-catalog-quarterly.yml`):
- Each quarter: harvest new candidates from CES (Jan), SID Display Week
  (May), Computex, GTC, Apple/Google/Microsoft/NVIDIA keynotes, FDA/DOE/
  regulator approvals, Wikipedia "first" lists; append to `events.jsonl`;
  re-run the full pipeline; refresh this report's benchmark section.
- **Benchmark tracked:** `catalog_events`, `us_obs`, `pct events with
  |announcer CAR m5p20|>2%`, `peer-vs-placebo mean gap`, `pre10 drift`,
  `thai basket electronics-vs-other gap`. The catalog "earns its keep" if
  peer-lift and pre-drift stay significant as N grows; if peer-lift decays
  toward placebo, the event definitions are too loose.

## Files

- `experiments/tech-shock-events/catalog/events.jsonl` — 96 events
- `experiments/tech-shock-events/catalog/RUBRIC.md` — taxonomy + rules
- `experiments/tech-shock-events/{fetch_prices,event_study,thai_transmission,placebo}.py`
- `experiments/tech-shock-events/data/{event_study,thai_transmission,placebo_us,placebo_thai}.csv`, `summary.json`, `placebo_summary.json`, `us_prices/` (cached)
- `docs/reports/tech-shock-events-2026-12-14.{md,json}` — this report

## Reproduce

```bash
cd experiments/tech-shock-events
python3 -m venv .venv && .venv/bin/pip install pandas numpy scipy
.venv/bin/python fetch_prices.py        # ~90 Yahoo tickers, cached
.venv/bin/python event_study.py         # US market-model CARs
.venv/bin/python thai_transmission.py   # SET electronics basket
.venv/bin/python placebo.py             # random-date control
```

SET index + Thai history were pulled from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` (dispatch worktrees lack the gitignored data dir — known pitfall).
