# Dispatch outcome — lab-news-event-feeds-review (OPS-2607)

Follow-on to OPS-2596: built the review→promote pipeline for
`experiments/fdi-sector-impact/data/news_candidates.jsonl` so a candidate
flows RSS → review → catalog → CAR row with no manual file editing.

## What changed (branch `dispatch/20261215-203844-follow-on-to-ops-2596-news-eve`)

All work committed on the dispatch branch (2 commits: checkpoint
`563183780a1` + `c3605577da0`). Nothing pushed, nothing deployed.

- `experiments/fdi-sector-impact/news_event_store.py` (new) — single
  implementation of candidate state + catalog append shared by the CLI
  and board-api. `candidates_view()`, `promote()`, `dismiss()`,
  `build_catalog_row()`; cid = sha1("market|norm(title)")[:12]
  back-computed for pre-cid rows.
- `experiments/fdi-sector-impact/news_event_feeds.py` (extended) —
  ~80 RSS feeds: 13 theme + per-ticker stock feeds. TH: SET50+held
  union imported live from `gold-thb-usd-causality/live/
  fetch_set50_stocks.py` (51 TICKERS + 5 HELD) with `"<T> หุ้น"`
  queries; US: 14 instruments matching `fetch_us_prices.py` TICKERS
  via `US_STOCK_QUERIES` (ETF→sector/asset query, bare tickers are
  noise). Candidates carry `cid` + `ticker_hint`. New flags:
  `--market`, `--no-stocks`, `--digest` (posts new-candidate comms to
  the lane card via board-api `/comment`).
- `experiments/fdi-sector-impact/news_event_promote.py` (new) — CLI
  `list/show/promote/dismiss`; promote defaults direction=neutral,
  baskets=ticker_hint; both human-overridable.
- `scripts/board/board-api.py` — `GET /news-candidates`
  (`?market=&state=&since=&limit=&offset=`) and `POST /news-event`
  `{op:promote|dismiss,cid,...}`. Lazy-imports news_event_store (503
  degrade if missing); catalog append queued to the post-lock commit
  worker; audit comms to `lab-news-event-stock-study` (or body.card).
- `experiments/fdi-sector-impact/fetch_set_archive.py` — watch list
  now unions SET50+held (single-ticker TH baskets get prices); new
  `--refresh` mode upserts the current-year siamchart zip by date
  (auto-falls-back to full bootstrap on empty data dir).
- `docs/ssot/infrastructure/ssot.jobs.yml` — two new idc03 systemd
  jobs + rendered units under `systemd/generated/idc03/`:
  - `news-event-feeds` — daily 06:05 (+5min jitter), persistent,
    30m timeout, `python3 news_event_feeds.py --digest` in the served
    checkout `~/CascadeProjects/chaba-tony-dell/experiments/
    fdi-sector-impact`, env `BOARD_API=http://127.0.0.1:8787` +
    `NEWS_EVENT_DIGEST_CARD=lab-news-event-stock-study`.
  - `news-event-study` — daily 06:35, persistent, 1h timeout, chained:
    .venv self-bootstrap (uv or venv+pip pandas/numpy/pyyaml) →
    `fetch_us_prices.py --force` → `fetch_set_archive.py --refresh` →
    `news_event_study.py all`.
- `docs/ssot/jobs/experiments/2026-12-15-news-event-feeds-review.yml` —
  trail doc.

Architecture note: jobs run on **idc03 in the served checkout**
(`chaba-tony-dell`) because board-api's REPO is that tree and
`data/` is gitignored — candidates land where `GET /news-candidates`
reads them, and catalog promotes commit through board-api's existing
machinery. `condition_path` on both units guards pre-merge runs.

## Verification performed

- `python3 -m py_compile` on all new/edited files — OK.
- `news_event_feeds.py --dry-run --no-stocks` — 1163 candidates from
  theme feeds, real RSS data, clean TH/US relevance.
- Promote round-trip in /tmp sandbox: list → promote (catalog row
  appended with correct schema, state marked) → double-promote
  refused → dismiss → state filter — all OK.
- `board-api.py --selftest` — ok; `do_news_candidates`/`do_news_event`
  exercised directly (empty view, ValueError paths).
- `render-jobs.py --check` — 508 jobs valid; units render correctly.
- **Deliverable 5 (RBA CARs)**: ran `news_event_study.py us` in a
  scratch uv venv against synthetic `data/us_prices/*.csv` (170
  business days × 14 instruments). Result: RBA event
  `us-news-20261215-rba-gold-sale` → 16 CAR obs across GLD +
  AUDUSD=X × 8 windows, GLD sign_hit=2/2 (bearish), AUDUSD=X neutral
  unscored; forward windows NaN at the data edge as designed. The
  mechanism is proven; **real CARs populate on idc03 after install**
  (idc03's served checkout currently has no `data/` at all — first
  study run bootstraps everything).

## Pending (post-merge, not dispatchable from here)

1. Merge dispatch branch → `git pull` in idc03's `chaba-tony-dell`.
2. `python3 scripts/render-jobs.py --host idc03 --ids
   news-event-feeds,news-event-study --install` on idc03.
3. Card has **no `auto_done_when` checks** — per job-card rules,
   kanban-act holds it in review until `news-event-feeds.timer` +
   `news-event-study.timer` are active; jobs-render-drift.py will FAIL
   daily until installed.
4. First `news-event-study` run is heavy (venv + ~102MB siamchart
   bootstrap + 14 Yahoo fetches) — 1h timeout covers it; Persistent=true
   catches missed days.
5. Real RBA CAR verification: after first study run,
   `grep rba-gold-sale data/news_event_study_us.csv` on idc03.

Synthetic test data (`data/us_prices/`, study outputs) left in the
worktree's gitignored `data/` — harmless, worktree is ephemeral.

lessons:
- Google News RSS TH: bare ticker queries (OR, TOP, BH) return celebrity noise; `"<TICKER> หุ้น"` is clean for all SET50 names.
- Bare US ETF tickers (XLK, GLD) are noise in news copy — query the sector/asset name instead and carry the instrument in a separate hint field.
- fetch_us_prices.py `--force` IS its refresh mode (full-history refetch per ticker); default skip-if-exists is bootstrap-only.
- board-api card lock + `_queue_commit` already handles non-card repo writes — reuse `save(extra=[...])`/`_queue_commit` for catalog appends instead of new machinery.
- Dispatch worktrees lack the gitignored `data/` dirs — verify study pipelines with a scratch uv venv + synthetic price CSVs rather than assuming host data is reachable.
