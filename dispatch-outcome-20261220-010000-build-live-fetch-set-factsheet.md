# Dispatch outcome — set50-factsheet-wayback-history (2026-12-20 01:00, tony-omen)

## Verdict: no-op — spec already satisfied upstream; verified end-to-end

This card was fully delivered on 2026-12-12/13 (pilot on tony-macbook,
production harvest on tony-dell, merged to master via
`feat/set50-factsheets-wayback`). It was reaped doing→backlog by the
stalled-claim reaper on 2026-12-14 and re-dispatched 2026-12-19 with the
original spec verbatim. This run verified every spec item against the
committed code and the live tony-dell data store; nothing new to build.

## Verification performed

- **Code on master (this worktree):**
  `experiments/gold-thb-usd-causality/live/fetch_set_factsheets_wayback.py`
  + `live/nuxt_extract.js` (node:vm sandbox, devalue IIFE). Later commits
  added 8-worker parallel harvest and CDX self-heal
  (`a3ae438333b`, `6ea5b568b89`).
- **Local smoke pilot (this worktree, tony-omen):**
  `python3 live/fetch_set_factsheets_wayback.py --tickers AOT --langs th
  --limit 8 --workers 3` → CDX index cached to
  `data/set50_factsheets/cdx_index.json` (`pfx/th/AOT`), 8 snapshots
  downloaded via `web.archive.org/web/<ts>id_/`, 6 ok / 2 extract_fail
  (expected — 2022-23 captures are client-render, no `__NUXT__`),
  `snaps/AOT/*.json` + `set50_factsheet_panel.jsonl` (8 rows) emitted.
  Pipeline not bit-rotted.
- **Production state on tony-dell** (`~/CascadeProjects/chaba/
  experiments/gold-thb-usd-causality/data/set50_factsheets/`, gitignored):
  - `snaps/` — 51 ticker dirs, 1771 snapshot records
  - `set50_factsheet_panel.jsonl` — 1771 rows; status: 1346 ok,
    252 extract_fail (no `__NUXT__` payload — permanent client-render
    captures), 98 download_error (archive.org connection refused),
    75 no_highlight_data; 164 rows carry `asOfDate`
  - `valuation_panel.jsonl` 156 rows / 42 tickers (asOf 2025-01..2026-08);
    `fundamentals_panel.jsonl` 8110 rows; `xlsx_panel.jsonl` 3865 rows
  - `cdx_index.json` cached; `raw/` provenance WARCs kept
- **Continuity:** `set-factsheet-harvest.timer` (Sun 09:00 weekly
  --refresh+parse, next run today 09:03) and `set50-factsheet-collect.timer`
  (daily 18:30, last ran clean 6h ago) both armed on tony-dell — the
  harvest is now a recurring job, not a one-shot.

## Spec coverage

spec_coverage:
  - item: "(1) CDX index per ticker+lang (collapse=digest, statuscode=200) cached to data/set50_factsheets/cdx_index.json"
    status: done
    note: "cdx_prefix_rows() + CDX_CACHE; verified — cdx_index.json written on tony-omen pilot and populated on tony-dell"
  - item: "(2) download snapshots via web.archive.org/web/<ts>id_/<orig> with politeness delay, skip+mark truncated payloads and Wayback error stubs"
    status: done
    note: "WB_URL id_ fetch, --delay/--workers, truncated/extract_fail/download_error statuses in snap records"
  - item: "(3) extract window.__NUXT__ via node:vm sandbox (devalue IIFE) -> JSON"
    status: done
    note: "live/nuxt_extract.js — vm.runInContext on the __NUXT__ IIFE slice; exercised by pilot (6 ok extracts)"
  - item: "(4) normalize to data/set50_factsheets/<T>/<ts>_<lang>.json keeping highlightData+profile+quote.info subtree + raw-payload hash"
    status: done
    note: "Layout evolved to snaps/<T>/<lang>__<page>__<ts>.json (multi-page superset); quote subtree keeps factsheet.highlightData+profile+info, digest field = CDX payload hash"
  - item: "(5) emit panel CSV/JSONL data/set50_factsheet_panel.jsonl (ticker, snapshot_date, asOfDate, price, pe, pb, divYield, marketCap, ev, ebitda, evToEbitda, paidupCapital, turnover, 52wk hi/lo). Dedup by digest"
    status: done
    note: "set50_factsheet_panel.jsonl emitted (1771 rows on dell); field names peRatio/pbRatio/dividendYield/evToEbitdaRatio/ytdTurnoverRatio/yearHigh|LowPrice cover the spec set; collapse=digest + skip-existing dedup"
  - item: "Run pilot on tony-macbook, production harvest on tony-dell into gitignored data/"
    status: done
    note: "Pilot 2026-12-12 (card comms), harvest complete 2026-12-13 (51/51 tickers, 1771 snaps); re-verified live on tony-dell 2026-12-20; weekly harvest timer armed"
  - item: "VI project consumes the panel for historical valuation screens"
    status: done
    note: "Downstream consumers built same session: consolidate_set_factsheets.py -> valuation_panel.jsonl (156 rows), fundamentals_panel.jsonl, xlsx_panel.jsonl; forward collection under set50-factsheet-forward-collect (OPS-2250)"

## How to verify

- `ls experiments/gold-thb-usd-causality/live/fetch_set_factsheets_wayback.py experiments/gold-thb-usd-causality/live/nuxt_extract.js`
- On tony-dell: `wc -l ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/set50_factsheet_panel.jsonl` → 1771
- `systemctl --user list-timers | grep factsheet` on tony-dell → harvest + collect timers armed
- Local pilot artifacts (gitignored): `experiments/gold-thb-usd-causality/data/set50_factsheets/` in this worktree

lessons:
  - [set50-factsheet-wayback-history] Card re-dispatches can arrive long after close-out — always check card comms + `git log --follow` on the spec'd script before rebuilding; this one was fully delivered 2026-12-13.
  - harvest_summary.json on tony-dell reflects only the LAST run's tally (resume runs skip existing snaps), not cumulative — count statuses from set50_factsheet_panel.jsonl instead.
  - `--limit N` counts already-existing snaps toward the cap; on a fresh data dir it equals downloads.
  - Earliest Wayback captures (2022-23) are mostly client-render → extract_fail is expected, not a bug; SSR-rich highlightData starts ~2024-12.
