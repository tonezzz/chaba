# Dispatch outcome — lab-event-news-window-study

**Card:** lab-event-news-window-study · **Branch:** dispatch/20261216-093805-builds-on-news-event-feeds-py- · **Commit:** 7fc24759429 (not pushed, per rails)

## What changed

- `experiments/fdi-sector-impact/research/event_news_study.py` (new, ~1160
  lines) — full study pipeline: loads the live `news_candidates` pool
  (pulled 7,423 records from board-api `/news-candidates` on idc03 into
  gitignored `data/`; 7,422 after URL dedupe), loads 192 events (news
  catalog + FDI catalog + `event_classes.yml` archives), matches
  candidates→events (sector_tags ∩, ticker_hint→basket reverse-map,
  entity regex, EN+TH keyword overlap, score≥3), writes
  `data/event_news_links.jsonl` + window aggregates + CARs, tests
  hypotheses a–d vs a 400-row non-event placebo (bootstrap B=1000).
- `docs/reports/2026-12-16-event-news-window-study.md` — per-event table,
  hypothesis verdicts, coverage disclosure, reproduce steps.
- `docs/ssot/idea-register.yml` — new idea `news-event-windows`
  (verdict-dead at this coverage generation, `revisit_after` ~2027-02 on
  pool age) + `experiment_counts` entry (22 tests).
- `docs/ssot/jobs/experiments/2026-12-16-event-news-window-study.yml` —
  trail.

## Result

**Verdict: NULL — aggregated chatter adds no measurable predictive power
over CARs alone at current coverage (underpowered, not proven dead).**

- 16 events scored (done-when ≥10 met), 11 with ≥8 matches; 538 links.
- a. pre-window volume/sentiment ~ |CAR|: all n.s. (pre_n vs |CAR_m5_0|
  ρ=0.039 p=0.887; adequate subset ρ=−0.30 p=0.37).
- b. post drift ~ p20 continuation: ρ=0.46 p=0.21, n=9 — n.s.
- c. rumor≫day0 = informed positioning: ρ=−0.30 p=0.26; pre_n vs day0_n
  ρ=0.89 is mechanical (same items + coverage ramp).
- d. placebo: pre_n real 7.5 vs plac 0.04 (p=0) is **tautological**
  (event-term matching); the informative CAR placebo is null —
  |CAR_m5_0| real 0.974% vs plac 0.948% p=0.81; car_p20 p=0.368.
- Binding constraint: pool dense only since ~2026-10 (30–90/day),
  100–800/day since 12-08; pre-Sep-2026 events have zero coverage.
  Re-run as pool ages (idea-register revisit_after ~2027-02).

## How to verify

```bash
cd experiments/fdi-sector-impact
.venv/bin/python research/event_news_study.py --placebo 25 --boot 1000
# -> data/event_news_{links.jsonl,windows.csv,cars.csv,events.csv,
#    placebo.csv,placebo_detail.csv,study.json}
```

Report: `docs/reports/2026-12-16-event-news-window-study.md`.
Card comms posted (progress + final). No push, no deploy, no
candidate auto-promotion (review gate untouched).

lessons:
- news_candidates pool is gitignored and live-only on the idc03 served checkout — worktree/dispatch studies must pull `GET /news-candidates?state=all&limit=500&offset=N` into `data/news_candidates.jsonl` first; it is NOT in git.
- Candidate-pool coverage is feed-age-limited: dense only ~30-90 items/weekday since 2026-10 and 100-800/day since 2026-12-08; pre-window event studies need the pool to age (or a backfill) — matched-event counts are coverage-selected, so report n and coverage span, not just verdicts.
- Placebo design trap: matching candidates by event-specific terms makes "real events beat placebo on match counts" tautological — only CAR/return-side placebo comparisons are informative; say so in the report.
- `detect_lag_h`-style fetched_at−pub metrics are meaningless for bulk-pulled pools (days, not detection latency) — keep as disclosure-only fields.
- System python lacks pandas on tony-omen; use `experiments/fdi-sector-impact/.venv/bin/python` for the lane scripts.
