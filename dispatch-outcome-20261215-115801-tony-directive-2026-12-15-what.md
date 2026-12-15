# Dispatch outcome — devin lane serialization / global concurrency cap (OPS-2527)

Card: `devins-lane-serialization-global-concurr-9b0ff1` · attempt 1 · host tony-macbook · branch `dispatch/20261215-115801-tony-directive-2026-12-15-what` · commit `25e3b0b3994`

## What was built

A fleet-wide semaphore for `executor=devin` dispatches, per Tony's directive "devin lane one by one, and hold out when hit the limit":

- **board-api `/devin-lane`** (`scripts/board/board-api.py`) — atomic `acquire`/`check`/`release`/`presence`/`status` under the ready lock. Gate order on every acquire: (1) devin-family `/brake` hold → `rate_limit_hold`; (2) staggered release — each host becomes eligible at `brake_until + sha1(host)` offset in `[60,300)s` → `stagger`; (3) global live-lease cap → `cap` (`BOARD_API_DEVIN_CAP`, default **1**, `0`=uncapped). `BOARD_API_DEVIN_GATE=0` is the kill switch. `do_brake` mirrors devin-family arm/clear into lane state so `hold_s` measures whole outages. Per-ICT-day stats (14d): `claims, adopted, denied_hold, denied_stagger, denied_cap, completed, failed, ended, rate_limits, hold_s`.
- **runner-agent** — acquire inside `claim_pass` before `/action do=claim` (deny → defer note, no attempt burned); `devin_lane` flag on state; releases in `finish_pass`/abandon/`_enter_awaiting`; presence heartbeat in `main()`. `_claim_uses_devin` mirrors executor resolution so opencode/claude/nlm/script/servable-kk_mac claims are never gated.
- **kanban-dispatch** — lane status projected into `claim_pass_gate` + per-cycle slot cap before `mark_start`; `start_pending` acquires before dispatch start with `_lane_defer_revert` un-burning the attempt on deny; presence from prescan; releases flushed in phase B (never under the card flock); `ratelimit_record` now posts `family=devin` to `/brake`.

Lease identity is `host|card` (not owner-scoped) so the two launchers on one host can't double-count a session. All clients fail open on transport error / non-200 / pre-endpoint 404 — a dead semaphore never stalls the fleet.

## Result / verification

- `tests/board/test_devin_lane_gate.py` — **22 tests, all pass**: cap serialization, idempotent refresh, cross-owner single lease, hold→stagger→grant progression, per-host offset determinism, `clear_all` hold_s banking, presence adopt/drop, daily counters, TTL expiry, gate-disabled, fail-open client contracts, `_lane_defer_revert` un-burn.
- Regression sweep green: `test_fleet_rate_limit_brake`, `test_claim_order`, `test_runner_agent_{lane,retry,primer,remote_cap,gate,reconcile}`, `test_runner_defer_spam`, `test_blocked_by_dangling`, `test_kanban_dispatch_{rails,rearm,card_index}`, `test_build_task_regressions`, `test_dispatch_close_out` (67), `test_dispatch_runner_resilience`, `test_board_api_{main,mutations,reads}`.
- Fixed a real test-isolation bug found en route: claim_pass suites were reading the **live** `fleet-brake-cache.json` and flaking during actual holds (a devin hold was active during this session). All claim_pass test classes now stub `FLEET_BRAKE_ENABLED`/`DEVIN_LANE_ON`.
- Trail: `docs/ssot/jobs/kanban/2026-12-15-devin-lane-semaphore.yml`.

## Before / after — documented early verdict

The ≥48h soak cannot run in-session (the endpoint 404s until merge+deploy; stats accrue from the first hold after that). Early verdict per the card's escape clause:

- **Before (live snapshot 2026-12-15 12:35 ICT):** `GET /brake` on idc03 showed an active devin hold armed by tony-macbook at 12:17 ICT (`sig=RateLimit`, ttl=1800s, until 12:47 ICT) — the exact herd condition this card targets; `/devin-lane` → 404 (not yet deployed).
- **After:** mechanism committed; activates on merge → board-api restart on idc03 (served checkout) + runner-agent pin sync (manifest bumped in-commit) + kanban-dispatch exec-checkout pull. No manual deploy performed (dispatch rails).
- **Soak read-out:** `GET /devin-lane?host=<h>` → `stats` gives per-ICT-day `claims / denied_{hold,stagger,cap} / completed / failed / rate_limits / hold_s`. Compare 3 days before vs after; success = claims stay ~1-in-flight during holds, `denied_stagger` absorbs the release wave, `hold_s` per day drops vs the ~30min×N-host pattern. If serial-1 still stalls >2h continuously → that's the OPS-2523 paid_frontier trigger evidence.

## How to verify

```
python3 -m unittest tests.board.test_devin_lane_gate        # 22 tests
curl -s 'https://idc03.taila0626a.ts.net:10000/devin-lane'  # post-deploy: gate/cap/inflight/stats
curl -s 'https://idc03.taila0626a.ts.net:10000/devin-lane?host=idc03'
```

Env knobs (all on the board-api unit / runner env): `BOARD_API_DEVIN_GATE` (1), `BOARD_API_DEVIN_CAP` (1), `BOARD_API_DEVIN_STAGGER_MIN_S/MAX_S` (60/300), `BOARD_API_DEVIN_LEASE_TTL_S` (900), `BOARD_API_DEVIN_STATS_DAYS` (14); client side `RUNNER_DEVIN_LANE`/`KANBAN_DEVIN_LANE` (1), `*_DEVIN_LANE_TIMEOUT_S` (10).

lessons:
- runner-agent claim_pass unit tests must stub FLEET_BRAKE_ENABLED and DEVIN_LANE_ON — they read the live ~/.local/share/runner-agent/fleet-brake-cache.json and flake whenever a real hold is active.
- board-api state helpers that derive the tmp path from READY_STATE_DIR but replace DEVIN_LANE_FILE break when tests redirect only one of them — derive tmp from the target file itself.
- Advisory fleet-state writes hooked into /brake must be try/excepted — a brake op can never be allowed to fail on lane-accounting I/O.
- kanban-dispatch mark_start burns attempts before start_pending runs — any pre-launch gate deny needs an explicit revert (attempts-1, status->queued) or it silently eats the retry budget.
- Lease identity must be host|card, not host|owner|card — two launchers on one host observing the same session otherwise double-count against a global cap.
