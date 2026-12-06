# Dispatch outcome — board-api-perf-write-lock-next-latency (KNB-2010)

## What changed

`scripts/board/board-api.py` (commit `841ecbd` on dispatch branch):

- **`/board/next` materialized.** `rank_next_cards` output is cached
  under `_board_gen`, a counter `load_cards()` bumps whenever the set
  of card-file signatures (mtime/ctime/ino/size) changes — so writes
  from *any* process (board-api flock, kanban-commit, merge-sweep, hand
  edits) invalidate it with no TTL and no coupling. Response gains
  `"cache": "hit"|"miss"`.
- **cards.json parse cached** by file signature — the ~5MB rendered
  dump was re-read + `json.loads`'d on every `load_cards()` call (every
  `/cards` and `/board/*` request).
- **`/lock-stats` gains a `views` block** (`n`/`total_ms`/`max_ms` +
  hit/miss tags) so computed-view latency is measurable live, matching
  the existing write-flock telemetry.

New docs: `docs/kb/board-api-perf-slo.md` (SLO table + runbook +
sharding decision) and `docs/ssot/jobs/kanban/2026-12-06-board-api-next-view-cache.yml`.

## Metrics collected (spec item a)

Write-side instrumentation already existed and is live — pulled
`GET /lock-stats` on idc03 during the session:

- `/comment`: n=422, timeouts=31 (7.3%), wait_max=25.4s, hold_max=19.8s
  (a `card_path_ms`=19.7s fat-card outlier), load/save totals attributed.
- `/card`: n=148, timeouts=11; `/action`: n=158, timeouts=5;
  `/inbox`: n=9506, timeouts=5, 9408 waits <0.05s.
- Pattern: episodic saturation around the ~15-min kanban-commit cycle —
  steady state is fast, bursts 503. That is the designed backpressure.

Read side baseline: `/board/next` 0.48–0.68s idle, 0.8–2.3s under load
vs ~0.056s for a 404 route. Local repro on the real 718-card board:
cold `load_cards` 1.5s, warm 21ms, `rank_next_cards` ~46ms — so the
live latency was dominated by per-call cards.json parse + GIL
contention with concurrent writers; both now addressed.

## Decisions

- **(c) sharding/batching: rejected, documented.** The flock is shared
  with out-of-process writers (kanban-commit, git-safe-pull) that
  board-api can't shard; multi-card invariants (verify_action_write,
  commit_async, queue ordering) assume one serialization point; holds
  are already minimized and 503+retry is the designed backpressure.
  Revisit trigger recorded: sustained >1d timeout rate >2% or wait p95
  >5s → write-behind queue for comms-only mutations, not sharding.
- **(b) cache invalidation** uses file signatures rather than the write
  flock or TTL — external writers bust it for free and there's no
  staleness window.

## Verify

```bash
python3 scripts/board/board-api.py --selftest          # passed
curl -s https://idc03.taila0626a.ts.net:10000/board/next | jq .cache   # miss once, then hit
curl -s https://idc03.taila0626a.ts.net:10000/lock-stats | jq .views    # after deploy
```

Note: the change lands on the dispatch branch; it takes effect on
idc03 when the normal merge/deploy path promotes it — board-api runs
from the served checkout `chaba-tony-dell`.

lessons:
- /lock-stats already had full write-flock telemetry (wait/hold/timeout/phase attribution) — check it before building new metrics; the gap was read-side view latency, now in `views`.
- load_cards() re-parsed the ~5MB cards.json on EVERY call — signature-keyed payload cache is a cheap global win for all /cards and /board/* endpoints.
- board-api.py is importable for direct function testing (importlib spec_from_file_location) — good for verifying cache/gen logic without running the server; --selftest still the gate.
