# Dispatch outcome — fdi-project-announcement-sector-impact-s-8a34d9

**Card:** fdi-project-announcement-sector-impact-s-8a34d9 (Tony directive
2026-12-14: FDI/project announcements → sector impact; expand systematically
to US/EU/CN/VN)
**Result:** DONE — all four TH phases built and run, cross-country
framework generalized with US pilot, report + jobs trail committed.

## What changed

- `experiments/fdi-sector-impact/` — new experiment package:
  - `catalog/RUBRIC.md` + `catalog/events_th.jsonl` (29 events,
    2020-09→2025-11, 25 inbound / 4 outbound, lifecycle-tagged) and
    `catalog/events_us.jsonl` (9 events). Standalone generalized schema
    `{country,date,investor,home_country,target_sector,value,jobs,
    lifecycle,direction,source}` — OPS-2449 contract-intel never merged,
    so built fresh per the card's fallback instruction.
  - `sector_map.yml` — target_sector → Thai ticker baskets by chain tier
    (tier0 estates … tier4 utilities/banks/telecom); `registry/markets.yml`
    — per-market registry with `th`+`us` live entries and `eu`/`cn`/`vn`
    stubs documenting proxy choices.
  - `fetch_set_archive.py` (siamchart EOD zips → SET index + stock
    panels), `fetch_us_prices.py` (Yahoo → 11 sector SPDRs + SPY),
    `event_study.py` (market-model CAR, market-agnostic),
    `activity_regression.py` (monthly activity → next-month returns),
    `chain_ordering.py` (CAR peak-horizon by tier + monthly lead-lag h0-6).
- `docs/reports/fdi-sector-impact-2026-12-15.{md,json}` — full results.
- `docs/ssot/jobs/experiments/2026-12-15-fdi-sector-impact.yml` — trail.

## Findings

- Event study TH (29 events, 880 obs): utilities +2.83% p20 (t=2.31),
  estates +1.47%, banks +6.90% m5p126 (t=3.38); negatives construction
  −1.85% (t=−2.47), power −2.35% (t=−2.27). Signs match the
  estates-first chain hypothesis; nothing clears significance at n≈19.
- US pilot (9 events): XLI −2.16% (t=−4.98), XLY −5.03%, XLK +1.14%
  (t=2.53) — capex announcements read as cost, not revenue, for
  industrials.
- Activity regression: NULL both markets (TH pooled r=−0.05 t=−1.67
  n=1050 basket-months; US r=−0.04 t=−1.35).
- Chain ordering: no resolved tempo — most baskets peak at the longest
  drift window; lead-lag peaks scattered at noise level.
- Bottom line: binding constraint is catalog density (29 events/5y),
  not method. Machinery reruns cheaply; next lever is a real collector
  (BOI feed when reachable, SET filings, News RSS → same JSONL).

## How to verify

```bash
cd experiments/fdi-sector-impact
uv venv .venv && uv pip install pandas numpy pyyaml
.venv/bin/python fetch_set_archive.py && .venv/bin/python fetch_us_prices.py
.venv/bin/python event_study.py all
.venv/bin/python activity_regression.py all && .venv/bin/python chain_ordering.py
```

Outputs land in `experiments/fdi-sector-impact/data/` (gitignored) and
are consolidated in `docs/reports/fdi-sector-impact-2026-12-15.json`.
Commits on dispatch branch: `f92d6672c28` (catalog+event study),
`7fe9c88793c` (regressions+report+trail). Card comms posted.

## Notes / follow-ups

- No `needs-input` raised; no answers pending.
- `.gitignore` was briefly clobbered mid-session by a stray write —
  restored via `git checkout`; final tree clean.
- Worktree is ~48 commits behind origin/master at commit time;
  dispatch close-out merge handles it.
- "Lesson updated": captured in the jobs-trail `Gotchas encoded` block
  and the lessons list below (WP lesson-add needs idc03 creds, absent
  on mn01).

lessons:
- siamchart zip harvest: pass watch-list as a function arg — a module-level name the harvester references but never defines silently marks every file "bad" (NameError swallowed per-file).
- pandas 3.x: `pd.DataFrame(list_of_series)` transposes; build dict-of-series. Monthly returns must use last TRADING day per month, not calendar month-end.
- Regressions over sparse event activity must iterate the full catalog window (coverage ±6m) with zero-filled quiet months — iterating only event months collapses n to ~14 and biases the quiet sample.
- sector_map.yml: YAML 1.1 parses bare TRUE/FALSE as booleans — quote every ticker.
- Single-member baskets (US ETFs) need coverage gate of 1, not len(tickers)/2.
