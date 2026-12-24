# Dispatch outcome — lab-primary-source-feeds (OPS-2616)

Follow-on to OPS-2596/OPS-2607. Built primary-source event feeds
(BOI announcements + SET newswire) feeding the same
`data/news_candidates.jsonl` pool so the review→catalog→CAR pipeline
works unchanged. Done-when: a BOI or SET item lands in candidates
within ~15min of publication.

## What changed

### New
- `experiments/fdi-sector-impact/primary_source_feeds.py` (~535 lines)
  — one script, `--leg boi|set|all`, `--sink api|file`, `--days N`,
  `--dry-run`, `--all-symbols`. Emits the OPS-2607 candidate schema
  `{fetched_at,market,feed,tags_hint,ticker_hint,cid,title,source,pub,url}`
  with `feed='boi'|'set'`. Dedupe via `data/primary_source_seen.txt`
  (`leg|stable_id`) on top of server-side cid dedupe.
- `POST /news-candidates` ingest door in `scripts/board/board-api.py`
  — accepts `{records:[...]}` (≤500/POST) or a bare record; calls
  `news_event_store.ingest()` which validates, recomputes cid
  (caller-supplied cid ignored), and dedupes against both an
  ingest-seen file and every cid already in the pool via incremental
  append-only scan.
- `news_event_store.ingest()` in `experiments/fdi-sector-impact/news_event_store.py`.
- Jobs in `docs/ssot/infrastructure/ssot.jobs.yml` (~line 6463) +
  rendered units under `systemd/generated/`:
  - `primary-source-boi` — host idc03, every 15m, timeout 5m,
    served checkout `~/CascadeProjects/chaba-tony-dell`,
    `python3 primary_source_feeds.py --leg boi --sink file`.
  - `primary-source-set` — host tony_dell, every 15m, timeout 10m,
    `xvfb-run -a .venv/bin/python ../fdi-sector-impact/primary_source_feeds.py
    --leg set --days 2 --sink api` from gold-lab dir,
    `BOARD_API=https://idc03.taila0626a.ts.net:10000`.
- Runbook: `docs/ssot/jobs/experiments/2026-12-15-primary-source-feeds.yml`.

### Fixed en route
- `SET50_SRC` path bug in `news_event_feeds.py` and
  `fetch_set_archive.py` — pointed at `<repo>/gold-thb-usd-causality`
  (missing `experiments/`), so TH per-stock Google News feeds and the
  SET50+held archive union had been silently dead since OPS-2607
  merged (`th_stock_tickers()` returned `[]`).
- Added `site:boi.go.th` Google News RSS fallback feed to
  `FEEDS["th"]` in `news_event_feeds.py` (name `boi`).

## Source-access findings (verified 2026-12-15)

- `www.boi.go.th` / `boi.go.th`: Incapsula-walled for ALL scripted
  access (curl AND headed-Chrome from tony-omen get 403/incident
  pages; contract-intel recon agrees). Fallback = `site:boi.go.th`
  GN RSS.
- `osos.boi.go.th` (OSOS E-NEWS): NOT walled — plain HTTPS. Hub
  `/EN/news-group/203/E-NEWS/` → per-year groups
  (`/EN/news-group/<id>/Year-<yyyy>/`); server-rendered
  `news_post_small` blocks carry day+Mon+year, PDF/link href,
  viewCount id. Polls current+previous CE year; items are monthly
  e-news digest PDFs today — any future item types ride along.
- `set.or.th`: Incapsula-walled; `/api/set/news/search` works via ONE
  warmed headed-Chrome session (pattern from
  `contract-intel/live/contract_set_news.py`). Market-wide query (no
  symbol param) returns ~260 items/day with per-item `symbol`.
  Filtered to the 82-name watch universe (SET50 TICKERS+HELD UNION
  `sector_map.yml#th` baskets) because only watch names have price
  coverage for CARs — ~18 watch candidates/2d observed.

## Verification performed

- BOI leg live dry-run: 16 items parsed cleanly (6 from year-2026
  group, 10 from year-2025) — Thai/EN titles, RFC2822 pubs (+07:00),
  PDF URLs.
- SET leg live under xvfb+playwright on tony-omen: 522 wire items/2d
  → 18 watch candidates with Thai headlines, symbol→ticker_hint,
  newsdetails URLs.
- `store.ingest()` round-trip: valid rows land, invalid counted,
  replay all skipped (cid dedupe vs whole pool).
- `do_news_candidates_ingest()` exercised in-process: correct
  ingested/skipped/invalid counts.
- Live POST test against idc03 board-api during dev (endpoint now in
  tree; board-api self-restarts on merge via kanban-commit).
- `render-jobs.py --check`: OK, 510 jobs / 8 hosts; units rendered
  for idc03 + tony_dell.
- `py_compile` clean on all touched files.

## Pending post-merge (dispatch cannot merge/pull/install)

1. Merge branch → pull on idc03 `chaba-tony-dell` AND tony-dell
   `chaba` (data/ is gitignored; the served checkout is what
   board-api's `REPO` points at).
2. `python3 scripts/render-jobs.py --host idc03 --ids primary-source-boi --install`
   and `--host tony_dell --ids primary-source-set --install`.
3. board-api restart on idc03 to pick up `POST /news-candidates`
   (`systemctl --user restart chaba-board-api`) — kanban-commit's
   board-api.py-diff self-restart usually covers this, but verify
   the route answers before the SET job's first api-sink run.
4. Card lacks `auto_done_when` install checks → kanban-act holds
   review until timers are active; `jobs-render-drift.py` FAILs
   daily on declared-but-uninstalled units until then.

## How to verify after install

- `systemctl --user list-timers 'primary-source-*'` on both hosts.
- idc03: `tail ~/CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/data/news_candidates.jsonl | grep '"feed": "boi"'`.
- tony-dell: journal for `primary-source-set` shows `[set] page N: +20` lines and `[sink] api POST`.
- `curl 'https://idc03.taila0626a.ts.net:10000/news-candidates?market=th&limit=20'` — feed=boi/set rows appear unreviewed.

lessons:
- The whole chaba fleet shares one household egress IP: Incapsula walls www.boi.go.th AND set.or.th for every scripted client, but sibling hosts on different domains (osos.boi.go.th) are often NOT behind the same WAF — check subdomain siblings before reaching for playwright.
- SET `/api/set/news/search` needs NO symbol param for a market-wide feed (~260 items/day) — per-item `symbol` field lets you filter client-side; one warmed headed-Chrome session under xvfb suffices (contract-intel pattern).
- Compaction commits sweep the whole worktree: a session's uncommitted edits can land inside an auto-generated "Compaction summary" commit on the dispatch branch — check `git status`/`git show --stat` before assuming work is uncommitted.
- data/ is gitignored and board-api serves the SERVED checkout (chaba-tony-dell on idc03), not the dispatch worktree — ingest/file-sink jobs must target that checkout's data dir.
- board-api does NOT auto-reload on code change: new routes need `systemctl --user restart chaba-board-api` post-merge (kanban-commit self-restart covers board-api.py diffs).
