# Dispatch outcome — lab-event-calendar-analysis

**Card:** lab-event-calendar-analysis (follow-on to OPS-2596/OPS-2607/OPS-2616)
**Date:** 2026-12-15 · **Branch:** dispatch/20261215-221627-follow-on-to-ops-2596-ops-2607

## What was built

`experiments/fdi-sector-impact/research/event_calendar.py` +
`event_classes.yml` — per event class (8 total): timing regularity
(month/ISO-week histograms + chi-square vs uniform, successive-interval
mean/std/CV, interval-trend, month-shift, doy-trend) and anticipation
drift (market-model CAR over m5_0/m20_1/m20_0/m60_1/m60_0 vs placebo).

Placebo design: one CAR grid per (market, basket) computed at EVERY
valid trading day — the all-days column is the placebo distribution —
plus a month-matched subset (same month-of-year, class-year range ±1)
that controls "always up in December". Chosen over tech-shock-style
random pools because FOMC (~46d spacing) and BOT MPC leave no clean
random-date pool under a ±60d exclusion; the ~3% event-day contamination
is disclosed as conservative. Tests are bootstrap tests on means
(B=4000), never |CAR| thresholds; per-class Bonferroni-style threshold
0.05/n_cells.

## Results

- **Timing PROVEN for 4 classes** (scheduled verdict): bot_mpc
  58.1±8.8d CV=0.15; set_index_review 182.1±2.1d CV=0.011;
  motor_show 367.1±5.4d CV=0.015 week_R=0.99; fomc 46.1±6.4d CV=0.14.
  Concrete watch windows emitted (e.g. FOMC ~2027-01-24 → watch
  01-13..01-30; SET review ~2027-06-15 → 06-08..06-17; BOT MPC announced
  2026-12-23 → 12-10..12-31).
- **Anticipation drift NULL for all scheduled classes** after cell
  correction — FOMC m60_0 XLU +3.07% vs placebo +2.74% p=0.13. The
  apparent FOMC drift is unconditional volatility (KNOWN_PITFALLS trap
  confirmed empirically).
- **One survivor, opposite sign:** boi_approval pre-windows anomalously
  CALM — construction m5_0 |CAR| 0.66% vs placebo 2.27% (month p=0.004,
  all-days p<0.0001); banks same direction; power m20_0 month +6.8% vs
  +4.4% p=0.013 marginal. Interpretation: BOI batches are anticipated/
  leaked — positioning precedes the PR. Filed as falsifiable hypothesis.
- fdi_* catalog classes: irregular timing (CV 0.84–1.61) as expected;
  CAR cells fail correction at current catalog density.

## Deliverables

- `experiments/fdi-sector-impact/research/event_calendar.py`
- `experiments/fdi-sector-impact/research/event_classes.yml`
- `docs/reports/event-calendar-2026-12-15.{md,json}`
- `docs/ssot/jobs/experiments/2026-12-15-event-calendar.yml` (job trail)
- `docs/ssot/idea-register.yml`: new `event-calendar` idea (stage
  verdict-survives) + `experiment_counts.event-calendar` tests=360
- `data/event_calendar_{classes,car_cells,events}.csv` +
  `event_calendar_summary.json` (gitignored)

Done-when met: 8 classes scored with timing stats + pre-window CAR vs
placebo (≥3 required).

## How to verify

```
cd experiments/fdi-sector-impact
.venv/bin/python research/event_calendar.py            # ~8 min full run
.venv/bin/python research/event_calendar.py --classes fomc,set_index_review --boot 1000
```

Requires `data/set_stocks/*.csv` (siamchart harvest) +
`data/us_prices/*.csv` (Yahoo) — gitignored; regenerate via
`fetch_set_archive.py` / `fetch_us_prices.py` if absent.

## Notes / incidents

- A typo'd write path briefly created stray dir
  `~/CascadeProjects/dispatch-wt-...-ops-2607/` (missing `-ops-2596`);
  file moved into worktree and stray tree removed — verified gone.
- `fetch_set_archive.py` `ensure_watch_file()` (regenerates gitignored
  `data/watch.txt` from sector_map.yml) was already committed earlier
  this session — no diff remains.

lessons:
- es.WINDOWS is a module-level global in event_study.py — mutating it affects every importer in-process; restrict to needed windows after extending.
- car() uses iloc slices: t0i<60 silently wraps negative indices — always guard the estimation-window precondition before calling.
- For dense scheduled classes (FOMC ~46d), no ±60d-excluded random placebo pool exists; an all-days CAR grid doubles as the placebo distribution and is cheaper than per-class pools.
- augment_panels must run BEFORE filtering obs by panel membership or single-ticker baskets (SET50, GLD) silently drop all events.
- Double-check absolute paths on write/edit calls — a one-token typo created a stray directory tree outside the worktree.
