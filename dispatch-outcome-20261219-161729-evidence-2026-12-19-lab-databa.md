# Dispatch outcome — ops-executor-capability-floor (attempt 2)

## What changed

**POINT 1 — classify-time floor** (`scripts/board/dispatch_repos.py`):
- `kk_mac_route`/`claude_route` are now thin floor-aware wrappers over
  `_kk_mac_route_impl`/`_claude_route_impl`. Because BOTH stamping
  doors call the public fns — board-api `_apply_classify_at_queue`
  (queue time) and runner-agent's claim backstop — the floor covers
  both automatically. Author-declared `action.executor` pins are
  never floored (the route fns already return "" on any pin).
- `executor_floor_reason(card, executor)` returns `"repo-code spec"`
  only when the executor is in `EXECUTOR_FLOOR_EXCLUDE` (env
  `EXECUTOR_FLOOR_EXCLUDE`, default `kk_mac_local`) AND would route
  the card absent the floor AND the spec is repo-work.
- `repo_work_strength` → `strong` (bare build/implement,
  `lane_code_intent` verb+surface hits, write-verb+code-path with no
  report-noun between) or `weak` (repo path mention only). Strong
  always floors; weak floors unless `EXECUTOR_FLOOR_RO_RE` marks the
  spec read-only/probe/report-only/verify-only — the mirror guard.
  Gating on strength (not marker presence) is what keeps the real
  OPS-2658 card floored: its spec says "psql read-only" as a query
  METHOD while the deliverable is `Extend scripts/...` (strong).
- board-api posts `capability floor: kk_mac_local ineligible
  (repo-code spec) — falls through to lane routing` on a floor veto
  (class misses stay silent — `executor_floor_reason` re-checks
  would-route so no spurious comms).

**POINT 2 — retry-time re-route** (`scripts/board/merge-sweep.py` +
`dispatch_repos.py`):
- `fail_attempt` gained `probe=`; the zero-commit retry branch calls
  `dr.zero_commit_reroute(c, probe)` → on `capability_mismatch`
  (floored/small executor + repo-touching spec + tokens<10k OR
  duration<10min) `dr.apply_executor_reroute` stamps the tier-up
  executor (`EXECUTOR_TIER_UP`: kk_mac_local→devin,
  opencode-lite→devin) and drops stale contract fields
  (task_class, mismatched lane_envelope, opencode profile/model).
  Comm records `capability floor: executor X -> Y (cause; dropped: …)`.
  provider_flake keeps the executor; OPS-1741 streak/cap escalation
  untouched.
- Session-size evidence: `REMOTE_SESSION_PROBE` +
  `_local_exit_evidence` now return `exit_mtime` (exit_code mtime),
  `usage` (usage.json — opencode flat tokens, kk_mac nested ollama
  counts), `transcript` (devin final_metrics). Token/duration fall
  back to the lane-savings `{"tokens":{...}}` fragment in
  action.result and card comms started/finished stamps, so the
  heuristic still works with no probe (stranded-branch path).

**Tests**: new `tests/board/test_executor_capability_floor.py` (21
tests) + 3 integration tests in `test_merge_sweep.py`'s zero-commit
section; the new file added to `REPO_TESTS['chaba']` merge gate.

## Result / verification

- `pytest tests/board/test_executor_capability_floor.py
  test_merge_sweep.py test_queue_time_classify.py -x -q` → **160
  passed**; remaining merge-gate files → **181 passed**.
- OPS-2658 replay verified two ways: the real
  `lab-database-catalog.yml` (routing fields stripped) gives
  `repo_work_strength=strong`, impl would route `summary`,
  `kk_mac_route=''`, floor reason `repo-code spec`; and
  `test_zero_commit_capability_mismatch_reroutes_devin` replays the
  burn end-to-end → retry stamps `executor=devin`.
- Provider-flake boundaries tested: big session keeps kk_mac_local,
  devin stays devin, missing evidence defaults to same-executor.
- Jev code-decision consulted (verdict `gates-ood-suspect`; choice
  backend picked floor-inside-route-fns — applied).

## Notes / deviations

- Spec's example comm `… -> devin` is realized as fall-through +
  resolved-executor comms: at kk_mac-refusal time the final executor
  isn't known yet (claude/lane/envelope decide next), so the comm
  says "falls through to lane routing" and the existing
  classify/envelope comms name where it landed.
- runner-agent claim backstop inherits the floor silently through
  `kk_mac_route` — no per-claim comm (claim_pass would spam); the
  resolved executor still lands in the started-devin-task comm.
- Pre-existing env flakes seen (unrelated, runner-agent.py
  untouched): `test_runner_agent_lane.py` devin-path tests fail while
  the live fleet devin semaphore denies (this session holds a slot);
  `test_overloaded_host_still_claims_script` is host-load-dependent.

Trail: `docs/ssot/jobs/kanban/2026-12-19-executor-capability-floor.yml`.

lessons:
- kk_mac_route/claude_route serve BOTH board-api queue classify and runner-agent claim backstop — vetoes inside the route fns cover both doors.
- KK_MAC_MUTATING_RE lacks edit/extend/write/build/create — repo-work verbs slip past it; that's the gap the floor covers.
- An incidental 'read-only' method note must not exempt a BUILD deliverable — gate the mirror guard on signal strength, not marker presence.
- usage.json nests ollama counts under usage.usage; opencode writes flat input/output_tokens; devin tokens live in transcript.json final_metrics — probes must carry all three shapes.
