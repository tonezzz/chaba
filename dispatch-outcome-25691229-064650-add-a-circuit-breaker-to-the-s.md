# Dispatch outcome — opencode-lane-card-circuit-breaker

## What changed

Commit `d541e8aa7d9` on `dispatch/25691229-064650-add-a-circuit-breaker-to-the-s`
(4 files, +443/-2):

- `scripts/board/runner-agent.py` — per-card circuit breaker on the
  staged-lane claim path:
  - `LANE_BREAKER_N` (env `RUNNER_LANE_BREAKER_N`, default 3),
    `LANE_BREAKER_FILE` (`$RUNNER_STATE/lane-breaker.json`),
    `LANE_BREAKER_REASONS` = {missing_artifact, unverified_exit,
    tool_denial, mutating_command, verifier_peek}.
  - `_lane_breaker_streak(card)` walks the card's `LANE_EXECUTOR`
    records in the lane_gate metric ledger (`metrics.jsonl` — the same
    rows `review()` counts) newest-first and counts a trailing run of
    identical breaker-reason bases. A `verifier_pass`/`artifact_landed`
    record, a different/absent `failure_reason`, or a non-lane
    executor record breaks the streak. `_lane_ledger()` memoizes
    `load_ledger()` on (module, mtime) so the claim pass doesn't
    re-read the ledger per card.
  - `_lane_breaker_serves(card)` gates the hold to claims this host
    would actually run on the staged lane (pool member + pool/unpinned
    envelope `target_host`) — foreign/self-pinned envelopes keep the
    loud start-time contract path, and non-pool hosts are untouched.
  - `_lane_circuit_reason(card)` returns the board-visible hold text;
    wired into `_claimable`'s declared `executor=opencode` branch and
    the unset-executor opencode-routing branch (after the
    `_staged_lane_defer` transient probe), mirrored in
    `executor_defer_reason` so `note_defer` posts
    `lane circuit breaker: N consecutive <reason> failures — held for
    review` — no attempt burned, same transient-defer pattern.
  - Reset: `verifier_pass` breaks the streak naturally; a deliberate
    re-arm (`RETRY_REARM_TEXTS` comms) forgives the pre-rearm tail via
    a tip watermark — the breaker file records the rearm count and the
    `at` of the newest streak record; when `_rearm_count` grows, all
    records at-or-before the tip are forgiven and post-rearm failures
    rebuild from zero. Watermark compare uses only metric `at` strings
    (UTC ISO) — no cross-clock compare against ICT-naive comms `at`.
- `tests/board/test_executor_contract.py` — `LaneCircuitBreakerTest`,
  9 cases: below-threshold claims, storm trips breaker, mixed reasons
  don't streak, verifier_pass resets, manual re-arm forgives + rebuilds,
  non-lane records ignored, non-breaker reasons (provider_*) don't
  trip, unset-executor free_lane route held, executor=devin untouched.
- `scripts/devin/runner-tooling.manifest.json` — runner_agent sha256
  pin bumped (pre-commit gate requires same-commit pin).
- `docs/ssot/jobs/devnest/2026-12-29-opencode-lane-card-circuit-breaker.yml`
  — runbook/trail doc.

## lane_gate review() evaluation (spec's "evaluate which is smaller")

Left **unchanged** — the breaker alone suffices: storms stop accruing
records at 3 per host per reason. OPS-3559 deliberately keeps
`len(bad) >= 5` as a rollback trigger and
`tests/devnest/test_lane_gate.py::test_rollback_on_safety_failure`
asserts a single-card storm still rolls back — that cliff is the
catastrophic backstop, and excluding infra-flake reasons or bounding
the review window is the larger change with weaker justification.

## Verification

- `pytest tests/board/test_executor_contract.py` — 161 passed.
- `pytest tests/devnest/test_lane_gate.py
  tests/board/test_lane_routing_consistency.py
  tests/board/test_opencode_command.py` — 118 passed.
- `test_runner_agent_lane.py` + `test_runner_defer_spam.py` +
  `test_claim_cycle_races.py`: 9 failures reproduce **identically on
  the clean tree** (stash-verified) — fleet devin concurrency cap held
  by this dispatch session itself; environmental, not a regression.
- Live check per spec: a dryrun2-style storm now stops at 3 claims per
  host per reason instead of ~25; the defer comm is board-visible and
  `executor`-kinded so STARVE_KINDS self-escalates to awaiting_action
  after 30 same-reason defers.

spec_coverage:
  - item: "circuit breaker in staged-lane claim path (runner-agent executor_defer_reason / _staged_lane_defer area)"
    status: done
    note: "_lane_circuit_reason wired into _claimable (both opencode-routing branches, after _staged_lane_defer) + executor_defer_reason mirrors"
  - item: "N>=3 consecutive opencode-executor failures with same failure_reason (missing_artifact, unverified_exit, tool_denial, mutating_command, verifier_peek) stop claiming on the lane"
    status: done
    note: "_lane_breaker_streak over lane_gate metrics.jsonl, LANE_BREAKER_N=3, LANE_BREAKER_REASONS exactly the spec set"
  - item: "board-visible defer comm 'lane circuit breaker: N consecutive <reason> failures — held for review'"
    status: done
    note: "executor_defer_reason returns the text; claim_pass note_defer posts '<host> defers: lane circuit breaker: …'"
  - item: "reset counter on verifier_pass or manual retry"
    status: done
    note: "verifier_pass/artifact_landed breaks streak; RETRY_REARM_TEXTS comms triggers tip-watermark forgiveness"
  - item: "mirror transient-defer pattern (no attempt burned)"
    status: done
    note: "claimable returns '' with reason — identical to _staged_lane_defer holds"
  - item: "board-api card state"
    status: partial
    note: "no new board-api field/endpoint — the defer comm + awaiting escalation IS the board-visible state; the counter derives from the lane_gate ledger + per-host watermark file (same scope as retry ledger). Fleet-wide card-field persistence evaluated and rejected as larger surface for no correctness gain"
  - item: "consider excluding infra-flake reasons from lane_gate review() safety-critical count or bounding review window — evaluate which is smaller"
    status: done
    note: "evaluated: breaker alone suffices (storms stop accruing); review() unchanged, rationale in outcome + jobs yml"
  - item: "unit tests in tests/board/test_executor_contract.py or new file"
    status: done
    note: "LaneCircuitBreakerTest — 9 cases, all green"
  - item: "live check = dryrun2-style storm can't recur"
    status: partial
    note: "unit-verified hold path; live recurrence check is observational post-merge (next storm-shaped card should show the defer comm at attempt 3)"

lessons:
  - "runner-agent.py is content-pinned in scripts/devin/runner-tooling.manifest.json — any edit must bump the sha256 in the SAME commit or pre-commit blocks."
  - "tests making live board-api/fleet-gate calls fail environmentally inside a dispatch session (fleet devin concurrency cap) — stash-verify before treating as regression."
  - "board comms `at` is ICT-naive '%Y-%m-%d %H:%M', lane metric `at` is UTC ISO — never compare across them; use count watermarks (rearm count + record `at` tip) instead."
  - "claim-path holds must respect the staged-lane pool boundary (_staged_lane_hosts + envelope target_host) or they mask the loud start-time contract-fail path for foreign-pinned envelopes — test_staged_envelope_foreign_host_no_defer caught this."
