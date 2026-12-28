# Dispatch outcome — opencode-lane-card-circuit-breaker (attempt 2)

## What happened

Attempt 1 (idc02, dispatch/20261228-172737) implemented the full spec and
committed `5a53ee48a03`, but merge-sweep couldn't land it: conflicts with
origin/master in `scripts/devin/runner-tooling.manifest.json` and
`scripts/devnest/lane_gate.py`. Tony answered both merge-conflict
requests with "resolve — let devin resolve the conflict and land it".

This run cherry-picked `5a53ee48a03` onto current master
(`3cb8e89c57e`) as `4b6b7c65512` on
`dispatch/20261228-235140-add-a-circuit-breaker-to-the-s` and resolved
the conflicts:

- **lane_gate.py**: upstream had meanwhile landed OPS-3559 (count
  DISTINCT CARDS for the safety-critical rollback math). Kept BOTH
  changes — the distinct-cards hold/rollback logic AND the
  `_infra_failure()` exclusion from `bad` (the spec's "smaller option").
  Adjusted the new lane_gate test's rollback assertion to use two
  distinct job_ids, since one card alone now only holds under OPS-3559.
- **runner-tooling.manifest.json**: re-pinned `runner_agent` sha256 to
  `53fd6cea…` = sha256 of the auto-merged `runner-agent.py` (neither
  parent's pin was correct for the merged content).

`runner-agent.py`, `test_executor_contract.py`, `test_lane_gate.py`
auto-merged cleanly; all breaker symbols (`_staged_lane_hosts`,
`_host_key`, `_canon_host`, `RETRY_REARM_TEXTS`, `oc_profiles_module`,
`_act`) verified present in the merged file.

## Result

Branch is a fast-forward over origin/master — merge-sweep should land
it cleanly this time.

- `scripts/board/runner-agent.py`: `_lane_breaker_defer()` scans the
  lane_gate metrics ledger (mtime-cached) newest-first; LANE_BREAKER_MIN
  (env `RUNNER_LANE_BREAKER_MIN`, default 3) consecutive same-base-reason
  failures in {missing_artifact, unverified_exit, tool_denial,
  mutating_command, verifier_peek} on one card returns a hold reason —
  no attempt burned. Wired into `_claimable` on both opencode routes
  (declared executor + implicit lane routing) ahead of the transient
  probe, and mirrored in `executor_defer_reason` so the board gets the
  defer comm. Streak resets on `verifier_pass` or a `RETRY_REARM_TEXTS`
  comms newer than the streak records (UTC+7→UTC compare). Pool-scoped
  like `_staged_lane_defer`.
- `scripts/devnest/lane_gate.py`: `review()` safety-critical `bad` count
  excludes `_infra_failure()` records.
- `docs/ssot/jobs/devnest/2026-12-28-opencode-lane-card-circuit-breaker.yml`:
  runbook/trail doc (session line updated for the rebase).
- Tests: `LaneCircuitBreakerTest` (9 cases) in
  tests/board/test_executor_contract.py;
  `test_infra_flake_excluded_from_safety_rollback` in
  tests/devnest/test_lane_gate.py.

## Verification

- `pytest tests/devnest/test_lane_gate.py` — 74 passed.
- `pytest tests/board/test_executor_contract.py` — 161 passed.
- `pytest tests/board/test_runner_tooling_contract.py` — 23 passed
  (manifest pin gate).
- `pytest tests/devnest/test_opencode_profiles.py
  tests/board/test_runner_agent_lane.py
  tests/board/test_runner_agent_retry.py
  tests/board/test_dispatch_runner_resilience.py` — 180 passed, 8
  failed, all environmental/pre-existing:
  - `test_opencode_profiles.py::IndependentReview::
    test_bad_finalization_does_not_hide_safety_rollback` FAILS on clean
    master too (verified by checking out master's lane_gate.py) —
    pre-existing, unrelated.
  - 7 `test_runner_agent_lane.py::StartTaskLaneTest` failures are the
    live fleet devin rate-limit hold ("fleet devin rate-limit hold
    active") — environmental live-state gate, not this diff.
- Live check (dryrun2-style storm can't recur): not runnable here —
  needs a deployed runner-agent on a lane-pool host; first real trip
  posts 'lane circuit breaker' defer comms on the offending card.

spec_coverage:
  - item: "circuit breaker in staged-lane claim path (runner-agent executor_defer_reason / _staged_lane_defer area + board-api card state)"
    status: done
    note: "_lane_breaker_defer wired into _claimable (both opencode routes) + executor_defer_reason; defer comm IS the board-visible state via note_defer — no board-api change needed"
  - item: "N>=3 consecutive same-failure_reason opencode-executor failures (missing_artifact, unverified_exit, tool_denial, mutating_command, verifier_peek) stop claiming + stamp 'lane circuit breaker: N consecutive <reason> failures — held for review'"
    status: done
    note: "LANE_BREAKER_MIN default 3, LANE_BREAKER_REASONS frozenset, exact message format; LaneCircuitBreakerTest covers trip/below-threshold/mixed-reason"
  - item: "reset counter on verifier_pass or manual retry"
    status: done
    note: "verifier_pass record breaks streak scan; RETRY_REARM_TEXTS comms bounds streak to post-retry failures"
  - item: "mirror transient-defer pattern (no attempt burned)"
    status: done
    note: "returns hold reason from _claimable/executor_defer_reason exactly like _staged_lane_defer — claim skipped, no attempt"
  - item: "evaluate excluding infra-flake reasons from lane_gate review() safety-critical count vs bounding review window — breaker alone may suffice"
    status: done
    note: "chose the smaller option: _infra_failure exclusion from bad count (upstream OPS-3559 distinct-cards change kept alongside); rationale in lane_gate comment + jobs doc"
  - item: "unit tests in tests/board/test_executor_contract.py or new test file"
    status: done
    note: "LaneCircuitBreakerTest 9 cases + test_infra_flake_excluded_from_safety_rollback; all pass"
  - item: "live check = dryrun2-style storm can't recur"
    status: partial
    note: "not runnable in dispatch — requires deployed runner-agent on lane-pool host; unit coverage + code path verified; first live trip observable via 'lane circuit breaker' defer comms"

lessons:
  - "runner-tooling.manifest.json sha256 pins the MERGED file content — after any auto-merge of runner-agent.py, recompute sha256sum of the result; neither parent's pin is valid."
  - "lane_gate.review() upstream changed under this card (OPS-3559 distinct-cards) — re-check review() semantics before assuming the old threshold logic; single-card safety failures now HOLD not rollback."
  - "tests/board/test_runner_agent_lane.py StartTaskLaneTest fails environmentally when a live fleet devin rate-limit hold is active — check the error text before treating as regression."
  - "test_opencode_profiles.py::test_bad_finalization_does_not_hide_safety_rollback was already failing on clean master — pre-existing, not this diff."
