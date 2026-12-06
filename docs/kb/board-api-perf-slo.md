# board-api — performance SLOs and lock-contention runbook

**Status:** active (card `board-api-perf-write-lock-next-latency`,
KNB-2010). Companion to `board-api-write-door.md` (endpoint contract)
and `board-api-read-door.md` (read projections). This file is the
degradation contract: what "slow" means, where to measure it, and what
to do when the numbers move.

## Where the metrics live

`GET /lock-stats` (no auth needed beyond the usual tailnet/loopback
read path) returns two blocks:

- **`paths`** — per write-endpoint flock telemetry, accumulated since
  the service started:
  - `n`, `timeouts` (503 "board write lock saturated — retry" answers),
    `wait_s_total/max` (time spent in `acquire_lock`),
    `hold_s_total/max` (time inside the flock), wait/hold bucket
    histograms, and in-flock phase attribution (`load_ms`, `save_ms`,
    `card_path_ms` totals+max) so a slow hold names its culprit.
  - `held_now` — live flock holds with age + thread.
- **`views`** — per computed-view latency (`n`, `total_ms`, `max_ms`,
  `hit`/`miss` cache tags). Currently `/board/next`.

A hold past `BOARD_API_LOCK_HOLD_ALERT_S` (default 120s) makes the
watchdog dump every thread's stack to the journal — the wedge names
its culprit instead of needing py-spy mid-outage.

## SLO targets

| surface | metric | target | measured baseline |
|---|---|---|---|
| card writes (`/card`, `/comment`, `/action`, `/request`, `/respond`, `/card-set`, `/pipeline`, `/inbox`) | lock-wait p95 | < 2 s | see `/lock-stats` `wait_s_*` |
| card writes | 503 timeout rate | < 1% of writes/day | incident day 2026-12-06: `/comment` 31/422, `/card` 11/148 during the AUD-1944 filing burst — episodic, not steady-state |
| card writes | hold p95 | < 1 s (commits already post-lock) | most endpoints hold <0.25s; `/comment` hold_max 19.8s was a `card_path_ms`=19.7s outlier (fat-card YAML resolve), not the norm |
| `GET /board/next` | latency p95 | < 300 ms cache-hit, < 1.5 s miss | pre-cache 0.48–0.68s idle, 0.8–2.3s under fleet load (AUD-1944) |
| `GET /health`, static reads | latency | < 100 ms | ~55 ms observed |

Baselines drift — re-measure from `/lock-stats` rather than trusting
this table; the table exists so *change* is visible.

## What changed (this card)

- **`/board/next` is materialized.** `rank_next_cards` scans every
  card's text (~50ms compute on a 718-card board, more under GIL
  contention). The result is now cached under a **board generation**
  counter that `load_cards()` bumps whenever the set of card-file
  signatures (mtime/ctime/ino/size) changes — so writes from ANY
  process (board-api, kanban-commit, merge-sweep, hand edits) bust the
  cache with no TTL and no coupling. Response gains `"cache":
  "hit"|"miss"`; `/lock-stats` `views` shows the hit rate and latency.
- **cards.json parse is cached** by file signature — the ~5MB rendered
  dump was re-read + re-parsed on every `load_cards()` call (every
  `/cards` and `/board/*` request). One stat per call now.
- Per-file card YAML parse was already signature-cached
  (`_card_read_cache`); unchanged.

## Write-path contention: decision (spec item c)

**No per-card lock sharding, no write batching — documented as
acceptable.** Reasons:

1. The flock (`/tmp/board-api.lock`) is shared with **out-of-process**
   writers — `kanban-commit.sh`, `git-safe-pull.sh`, dispatch rails all
   flock the same file. Sharding inside board-api cannot reduce
   contention it doesn't own.
2. Multi-card invariants assume one serialization point:
   `verify_action_write` re-checks durability after release,
   `commit_async` batches the post-lock commit, queue ordering and
   `on_exists` races are only safe fully serialized.
3. Holds are already minimized: git commits moved post-lock
   (`commit_async` worker), phase timing attributes the remainder, and
   the 503+`retry_after_s` answer is the designed backpressure — every
   known caller retries.
4. Contention is **episodic**: it clusters around the ~15-min
   kanban-commit cycle and dispatch bursts, then drains. Steady-state
   `/inbox` shows 9408/9506 waits under 0.05s.

**Revisit trigger:** if `/lock-stats` shows a sustained (>1 day)
timeout rate >2% or wait p95 >5s, the next lever is a write-behind
queue for comms-only mutations (`/comment`, `/inbox`) — they don't
affect `column`/`action` and could coalesce — NOT lock sharding.

## Verify

```bash
# live metrics
curl -s https://idc03.taila0626a.ts.net:10000/lock-stats | python3 -m json.tool

# next-view cache: first call miss (~rank cost), rest hit (~load_cards only)
for i in 1 2 3; do
  curl -s 'https://idc03.taila0626a.ts.net:10000/board/next' \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["cache"], len(d["cards"]))'
done
```

Unit coverage: `python3 scripts/board/board-api.py --selftest` (the
board-gen counter is exercised implicitly — every do_create/do_comment
in the harness mutates card files and later `load_cards()` calls must
see the new signatures).
