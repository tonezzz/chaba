# Dispatch outcome — technology-shock-event-study-catalog-pro-28b3f5 (attempt 2, con01)

## What was delivered

Attempt 1 died on a provider rate-limit before doing any work (exit=1 URE,
9.9s CPU); this run started clean and completed all three phases.

- **Phase 1 — taxonomy + catalog:** `experiments/tech-shock-events/catalog/`
  with `RUBRIC.md` (5 classes, inclusion rules, honest-difficulty notes) and
  `events.jsonl` — **96 events, 2016–2026**, quality-filtered (ambiguous
  firsts dropped, incremental_refresh control cases kept). The TCL printed-TV
  thread is cataloged end-to-end: EV-0013 prototype (Jan 2020) → EV-0024
  QD-OLED CES 2022 → EV-0079 full inkjet-printed OLED family SID 2025 →
  EV-0087 CES 2026 extension (incremental control).
- **Phase 2 — event study:** `fetch_prices.py` (Yahoo chart API, ~90
  tickers cached to `data/us_prices/`), `event_study.py` (market model vs
  SPY, windows pre10/day0/m1p1/m5p1/m5p5/m5p20/m5p60, roles
  announcer/peer/supplier/competitor/customer/partner), `thai_transmission.py`
  (SET electronics basket DELTA/HANA/KCE/COM7 vs SET index, next-SET-day
  mapping), `placebo.py` (random event-free dates, same pipeline).
  **369 event×ticker observations**, 28 logged misses (delisted tickers,
  pre-IPO windows, non-US announcers).
- **Phase 3 — expansion loop:** catalog is an append-only JSONL ledger;
  quarterly re-run revalidates on the growing catalog. Job trail:
  `docs/ssot/jobs/experiments/2026-12-14-tech-shock-catalog-quarterly.yml`
  with the benchmark metrics to track.

## Findings (report: docs/reports/tech-shock-events-2026-12-14.{md,json})

- Announcers **underperform** post-event: m5p20 CAR −3.98% (t=−2.42,
  p=0.018) vs placebo −1.64% — sell-the-news; robust pre/post-2023 and
  ex-TSLA/NVDA.
- Same-space **peers outperform**: +3.34% (t=+2.47, p=0.014) —
  category-validation effect; strongest in new_category_launch (+3.8%).
- **Pre-event drift +1.90%** over [-10,-1] vs ~0% placebo — announcements
  are anticipated; announcement-date CARs understate total impact.
- Documented suppliers of the NEW tech ~flat at daily granularity.
- **Thai angle:** no robust transmission to SET electronics names
  (median ≈ 0; mean gap driven by Oct–Dec 2020 small-cap crash cluster).
  Recommendation: use the linkage-atlas I/O-weighted machinery for Thai
  transmission, not event CARs.

## Wiki/lesson trail

- Wiki lesson created via board-api: `lesson-f145d0637374`
  ("Tech-Shock-Event-Study-Method", level=working).
- Card comms posted with outcome summary.
- Job file committed under `docs/ssot/jobs/experiments/`.

## How to verify

```bash
cd experiments/tech-shock-events
python3 -m venv .venv && .venv/bin/pip install pandas numpy scipy
.venv/bin/python fetch_prices.py && .venv/bin/python event_study.py \
  && .venv/bin/python thai_transmission.py && .venv/bin/python placebo.py
```

Committed on `dispatch/20261214-221618-tony-directive-2026-12-14-tech`
(1 commit, not pushed per dispatch rules). Report JSON/MD committed;
price cache + intermediate CSVs are gitignored (regenerable).

lessons:
- Dispatch worktrees lack gitignored experiments/*/data/ — pull SET CSVs from tony-dell via scp; Yahoo .BK/.HK suffixes work for Thai/HK names but ^SET.BK returns 1 row (use local set.csv).
- Yahoo chart API 404s delisted tickers (VZIO post-Walmart, FSR/NKLA post-bankruptcy) — log as misses, don't silently drop; judge price-series sparsity on the event neighborhood not full history or pre-IPO names all fail.
- US-timed announcements map to the NEXT SET trading day (strictly-greater date), not same-day.
- Event-study honesty needs a placebo: |CAR|>2% fires ~88% of the time on volatile tech names even at random dates — only mean-vs-placebo gaps are signal.
- Host has pip but no pandas/uv — python3 -m venv + pip install pandas numpy scipy works fine.
