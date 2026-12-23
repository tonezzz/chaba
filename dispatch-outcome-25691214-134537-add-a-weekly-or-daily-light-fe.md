# Dispatch outcome — news-feed-health-monitor

Card: `news-feed-health-monitor` (AUD-2403). Branch
`dispatch/25691214-134537-add-a-weekly-or-daily-light-fe`.

## What changed

- **`scripts/ada/news-feed-health.py`** (new) — weekly feed-health +
  source-diversity check:
  - For every feed in `scripts/ada/news-feeds.json` (25 feeds) and every
    lab Google-News query in the gold lab's `news_sentiment.py` ASSETS
    (6 feeds, imported so require/drop filters are reused verbatim),
    counts RSS items in the trailing 7d — raw and "usable" (post-
    `require`, i.e. what the pipelines actually consume).
  - Flags: `fetch-error` (always), `low-yield` (usable < floor, default
    3/wk, per-feed `min_weekly` override), `empty-feed` (0 items total =
    dead query), `zero N consecutive checks` (state-tracked streaks in
    `~/.local/state/news-feed-health/state.json`).
  - `event_driven: true` feeds (the 7 `gn-flood-*` entries, marked in
    news-feeds.json) skip the count floor — zero recent items is normal
    in dry season — and flag on fetch-error/empty-feed/`zero_flag_checks`
    instead.
  - Source-diversity stats per lab asset (xau/thb/set) from
    `news_headlines_*.jsonl`: n, distinct sources, top1/top3 share,
    social-source share; flags an asset at top1 >= 50% or <= 2 distinct
    sources (n >= 10) — relevance decay, not just outages.
  - Output = compact digest comment on the card via board-api
    `/comment` (NOT a new alert channel) + full report on stdout.
    Google-News politeness: 0.8s/req throttle + 6s/20s retry backoff
    (burst-fetching ~20 GN feeds drew HTTP 429 in testing).
- **`scripts/ada/news-feeds.json`** — `event_driven: true` on the 7
  gn-flood-* feeds; `_comment` documents the health fields.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new `news-feed-health`
  job, host tony_dell (lab JSONL lives there), `Sun *-*-* 12:30:00`,
  15m timeout, emit_run, persistent.
- **`systemd/generated/tony_dell/news-feed-health.{service,timer}`** —
  rendered via `render-jobs.py --host tony_dell --ids news-feed-health`
  (`--check` clean: OK 504 jobs).
- **`tests/ada/test_news_feed_health.py`** — 10 unit tests, all pass.
- **`docs/ssot/jobs/monitoring/2026-12-14-news-feed-health-monitor.yml`**
  — runbook/findings trail.

## Result / verification

- Done-when 1 (broken feed flags in one cycle): verified — test config
  with a dead GN query, refused connection, empty RSS, and stale-only
  RSS produced 4 flags in a single run; evidence posted on the card.
- Done-when 2 (baseline on card): live run posted 2026-12-14 13:56 —
  31 feeds checked, 0 flagged; diversity set n=31 src=23 top1=10%,
  thb n=32 src=22 top1=16%, xau n=46 src=30 top1=13%.
- `pytest tests/ada/test_news_feed_health.py` — 10 passed.
- `python3 -m py_compile` clean; `render-jobs.py --check` OK.

## Caveats / follow-ups

- **Job card install pending**: the unit is declared + rendered but NOT
  installed — dispatch close-out doesn't install. After merge +
  tony-dell repo-sync: `render-jobs.py --host tony_dell --ids
  news-feed-health --install`. kanban-act should hold the card in review
  until `news-feed-health.timer` is active (card has no auto_done_when
  install checks — noted per dispatch rails).
- **Duplicate dispatch race**: a second session
  (devin-task-20261214-134941 on tony-macbook, "attempt 2") implemented
  the same card concurrently with a different design (WP
  meta.source_feed counts + JSONL per asset:lang). Both branches add
  `scripts/ada/news-feed-health.py` → add/add conflict at merge;
  flagged on the card for whoever reconciles.
- Diversity windows are thin until ~2026-12-20 (JSONL persistence began
  2026-12-13).

lessons:
- Google News RSS 429s on ~20-feed bursts — throttle news.google.com
  (~0.8s) and retry 429/5xx or the health check itself looks dead.
- gn-flood-* GN queries return total=100 stale items with 0 in-window —
  count floors must exempt event-driven feeds or dry season false-flags.
- "Usable" (post-require) diverges hard from raw RSS counts
  (gn-fin-thb-en 43 raw / 17 usable) — floors belong on usable.
- A second dispatch raced this card on another host; check card comms
  for "attempt N" lines before assuming solo ownership.
