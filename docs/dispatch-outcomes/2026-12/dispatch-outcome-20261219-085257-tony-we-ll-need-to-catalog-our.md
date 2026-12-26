# dispatch-outcome: lab-data-asset-catalog

Card: `lab-data-asset-catalog` — "catalog our db/kb efficiently"
(KNB-0070 follow-up: generated index over sinks, no parallel registry).

## What changed

- **`scripts/data-asset-catalog.py`** (new, ~1450 lines) — generates
  `docs/ssot/generated/data-assets.yml`. Three discovery layers:
  hand-verified `STORE_SEEDS` (the card's seed list, every path
  ssh-probe-verified), ingest of the OPS-1989 hand-maintained
  `ssot.data-catalog.yml` declared assets (deduped by host+normpath),
  and exec/cwd data-path mining across all 531 `ssot.jobs.yml` jobs.
  Producer matching is exec/cwd-only (note mentions = consumers, not
  cadence evidence). Cadence derives LIVE from jobs.yml — it is the
  cadence SSOT, nothing copied.
- **`docs/ssot/generated/data-assets.yml`** (generated, committed) —
  80 stores: file=40 dir=20 db=7 api=9 feed=4. Per store: id, kind,
  host, path/endpoint, schema_hint, update{jobs,cadence,schedules},
  consumers, owner_card, sensitivity, last_write, status,
  stale_after_hours. Statuses: ok=48, untracked=19, declared=12,
  missing=1, stale=2. Supports `--query/--stale/--host/--kind/
  --status/--json` CLI filters plus `--no-probe/--no-api/--no-mddb`.
- **`scripts/board/board-api.py`** — `data_assets_view()` +
  `GET /data-assets[?q=&kind=&host=&status=&stale=&limit=]`, same
  read-only-filter contract as `/report-ledger`.
- **`stacks/web/public/apps/report-ledger/index.html`** — tabbed:
  Report requests (unchanged) + Data assets (tiles, search +
  kind/host/status filters, stale-first sort). Fetches
  `/apps/board-api/data-assets` through the existing Caddy
  `handle_path` proxy — no edge/Caddy changes needed.
- **`stacks/web/public/apps/apps.yml`** — entry retitled
  "Report Ledger · Data Assets".
- **`docs/ssot/jobs/board/2026-12-19-data-asset-catalog.yml`** —
  runbook with verify steps + follow-ups.

## Result vs done-when

- >=15 stores: **80**.
- Spot-checks (all probe-verified live):
  - `gold-position-json` -> host=tony_dell `~/gold-eval/gold_position.json`,
    cadence every 0.5h via `ylg-email-sync` (30m timer confirmed active).
  - `news-candidates-pool` -> host=idc03
    `~/CascadeProjects/chaba-tony-dell/experiments/fdi-sector-impact/data/news_candidates.jsonl`
    (the SERVED checkout — gitignored/live-only, per known pitfall),
    cadence ~15min via primary-source-boi/set + news-event-feeds.
  - bank-harvest -> live store on tony-dell (`~/bank-harvest/*`,
    kasset-summary fresh 0.5h cadence) AND legacy frozen copy on
    macbook correctly resolved as stale/untracked, not confused.
- Stale list: honest findings, not "all fresh" —
  - stale=2: `macbook-bank-harvest`, `macbook-gold-eval` —
    KNOWN-frozen legacy copies (`expect_stale`, documented).
  - missing=1: `moc-trade-monthly` — card-seeded, verified absent on
    idc03; `fetch_moc_trade.py` is ad-hoc and was never run on the
    served checkout. Genuine catalog finding.
  - The 6 initially-flagged live stores were event-driven false
    positives (write-on-change producers); verified producer timers
    alive, fixed with per-seed `stale_after_h` + notes — not hidden.

## How to verify

```
python3 scripts/data-asset-catalog.py            # regen (~40s, ssh probes)
python3 scripts/data-asset-catalog.py --no-probe --query gold
GET  https://idc03.taila0626a.ts.net:10000/data-assets?q=gold_position
GET  .../data-assets?status=stale   -> 2 macbook legacy copies
GET  .../data-assets?status=missing -> moc-trade-monthly
# UI: /apps/report-ledger/ -> "Data assets" tab (live once board-api
# on idc03 pulls master — endpoint code is in this commit)
```

Note: `/data-assets` goes live on idc03's board-api only after the
served checkout pulls this merge — the endpoint returns a clean
"catalog not generated"/404-style error until then; the generated
YAML itself is committed so any checkout can serve it.

## Not done (documented in runbook followups)

- Folding regen into `report-ledger-nightly` — edits a declared
  ssot.jobs.yml job = job-card territory (install evidence). Suggested
  as follow-up card on the board comms.
- Commit is on the dispatch branch only — no push, no deploy, per
  dispatch rules.

lessons:
- ssh <host> python3 - '<json argv>' breaks: remote shell re-splits JSON on spaces — embed paths as a Python literal inside the stdin script instead.
- SSH banner ("Authorized access only…") contaminates stdout — parse the LAST stdout line as JSON, never the whole buffer.
- Any HTTP response (even 404/405) proves an API door is alive — board-api POST doors have no GET route; only connection errors mean unreachable. MDDB /v1 needs POST /v1/stats.
- mtime-vs-cadence staleness false-positives on event-driven (write-on-change) producers — verify the producer timer is alive before flagging; fix with stale_after_h override + note, never by deleting the store.
- Seed-list filenames are guesses until probed — 2 of 3 card-seeded idc03 filenames didn't exist; real study outputs are news_event_study_{th,us}.csv + news_es_summary_{th,us}.json.
