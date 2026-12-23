# Dispatch outcome — board-api-perf-write-lock-next-latency (attempt 2)

## Result: no-op — work already merged by attempt 1

Attempt 1 (dispatch/25691206-195242-observed-live-2026-12-06-durin) completed the
card and merge-sweep landed it: merge `215803731ee` -> origin/master, verified.
This attempt verified the deliverables are present and live-state checked the
deployment.

## What attempt 1 delivered (verified in tree)

- `scripts/board/board-api.py` (commit `841ecbd4df5`):
  - `load_cards()` caches the ~5MB `cards.json` parse by file signature and
    maintains `_board_gen`, bumped on any card-file signature change regardless
    of writer (external writers bust the cache too).
  - `/board/next` result is materialized under `_board_gen` — full-board
    `rank_next_cards` scan runs once per board change instead of per call.
  - `/lock-stats` gains a `views{}` block with per-view latency + hit/miss.
- `docs/kb/board-api-perf-slo.md`: write p95 / next p95 SLOs; per-card lock
  sharding and write batching documented as rejected options.
- `docs/ssot/jobs/kanban/2026-12-06-board-api-next-view-cache.yml`: runbook.

## Live verification (2026-12-06 ~20:1x +07)

- `GET /board/next` on idc03: 200 in ~0.26-0.27s (two calls) — vs 0.8-2.3s
  observed during the incident. Consistent with the cache being effective.
- `GET /lock-stats` on idc03: **no `views` key** — the served board-api on
  idc03 is still running pre-merge code (the `views` block is unconditional in
  the merged code). The repo-sync pull happens hourly and board-api likely
  needs a restart to pick up the new module. Deploy/restart was out of scope
  for this dispatch; flagging so a follow-up can bounce the unit and confirm
  `views` appears in `/lock-stats`.
- Write side (`/card`, `/comment`, `/request`) unchanged by design — `/lock-stats`
  already had wait/hold/timeout/phase telemetry; incident data showed episodic
  timeouts, not a structural fix needed now.

## How to verify

1. `git log origin/master --oneline | grep 841ecbd` — commit present.
2. After idc03 board-api restart: `curl -s https://idc03.taila0626a.ts.net:10000/lock-stats | jq .views`
   should show `/board/next` with `n`, `total_ms`, `hit`/`miss` counters.
3. `curl -s -o /dev/null -w '%{time_total}' https://idc03.taila0626a.ts.net:10000/board/next`
   should stay well under the 2.3s incident ceiling.

## Commits this attempt

None — deliverables were already on origin/master; a zero-commit finish is
marked `no-op` on the card per dispatch rules.

lessons:
- merge-sweep can land a dispatch branch minutes after the session ends — always check card comms + `git log origin/master` before redoing work on attempt 2.
- Merged code != deployed code: check a live-only signal (here `/lock-stats` `views` key) before claiming the optimization is live; repo-sync + service restart lag behind master.
