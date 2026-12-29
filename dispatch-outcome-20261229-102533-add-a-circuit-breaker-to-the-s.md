# Dispatch outcome — opencode-lane-card-circuit-breaker (attempt 4)

## What happened

This card has three prior dispatch branches, none merged:

- `dispatch/20261228-172737-…` → `5a53ee48a03` (attempt 1, idc02):
  full implementation + lane_gate `_infra_failure` exclusion; merge
  held on conflicts + test gate.
- `dispatch/20261228-235140-…` → `4b6b7c65512` + `01916f81685`
  (attempt 2 rebase): conflicts resolved, tests green, still not
  landed.
- `dispatch/25691229-064650-…` → `d541e8aa7d9` (attempt 3): refined
  implementation — per-host watermark file, pool-boundary gating
  (`_lane_breaker_serves`), UTC-only rearm watermark, lane_gate
  review() deliberately left unchanged; all suites green; merge still
  not landed (test-gate hold on environmental `test_meta_json_also_
  recovers` / fleet-cap failures).

This run cherry-picked `d541e8aa7d9` (the newest, most refined
variant) onto current `origin/master` (`eda3023a001`) as `a9d8505cac5`
on `dispatch/20261229-102533-add-a-circuit-breaker-to-the-s`.

## Conflict resolution

Only `scripts/devin/runner-tooling.manifest.json` conflicted (content
pin). Resolved by recomputing `sha256sum scripts/board/runner-agent.py`
on the auto-merged result → `01d52f77…` — the pin must match merged
content, not either parent (known lesson). `runner-agent.py` and
`test_executor_contract.py` auto-merged cleanly; upstream's interim
changes (tony-dell added to `_staged_lane_hosts` pool, `push_capable`
timeout guard) coexist with the breaker — the pool widening is
compatible since `_lane_breaker_serves` reads the same pool.

## What the change does (unchanged from attempt 3)

- `LANE_BREAKER_N` (env `RUNNER_LANE_BREAKER_N`, default 3),
  `LANE_BREAKER_FILE` (`$RUNNER_STATE/lane-breaker.json`),
  `LANE_BREAKER_REASONS` = {missing_artifact, unverified_exit,
  tool_denial, mutating_command, verifier_peek}.
- `_lane_breaker_streak(card)` walks the card's lane executor records
  in the lane_gate `metrics.jsonl` ledger newest-first, counting a
  trailing run of identical breaker-reason bases; `verifier_pass` /
  `artifact_landed`, a different reason, or a non-lane record breaks
  the streak. `_lane_ledger()` memoizes `load_ledger()` on
  (module, mtime).
- `_lane_breaker_serves(card)` gates the hold to claims this host
  would actually run on the staged lane (pool member + pool/unpinned
  envelope `target_host`) — foreign/self-pinned envelopes keep the
  loud start-time contract path.
- `_lane_circuit_reason(card)` wired into `_claimable`'s declared
  `executor=opencode` branch and the unset-executor opencode-routing
  branch (after `_staged_lane_defer`), mirrored in
  `executor_defer_reason` → `note_defer` posts
  `lane circuit breaker: N consecutive <reason> failures — held for
  review`. No attempt burned — same transient-defer pattern.
- Reset: `verifier_pass` breaks the streak; a `RETRY_REARM_TEXTS`
  comms forgives the pre-rearm tail via a tip watermark (rearm count +
  newest streak record `at`, UTC ISO only — never compared against
  ICT-naive comms `at`).
- lane_gate `review()` safety-critical count left unchanged — the
  breaker alone suffices (storms stop accruing records at N per host
  per reason); OPS-3559's `len(bad) >= 5` rollback stays as the
  catastrophic backstop. Rationale in
  `docs/ssot/jobs/devnest/2026-12-29-opencode-lane-card-circuit-breaker.yml`.

## Verification

- `pytest tests/board/test_executor_contract.py` — 163 passed
  (incl. `LaneCircuitBreakerTest`, 9 cases).
- `pytest tests/board/test_runner_tooling_contract.py
  tests/devnest/test_lane_gate.py` — 96 passed (manifest pin gate).
- `python3 -m py_compile scripts/board/runner-agent.py` — OK.
- `pytest tests/board/test_runner_agent_lane.py
  test_runner_defer_spam.py test_claim_cycle_races.py` — 9 failures,
  all environmental/pre-existing: 8 × "fleet devin concurrency cap
  reached" (this dispatch session itself holds the slot) + 1 ×
  `test_queued_backlog_card_still_gets_unclaimable_note` reproduced
  identically with the pre-change runner-agent.py swapped in
  (stash-verified equivalent) — not a regression.
- Live check (dryrun2-style storm can't recur): observational
  post-merge — first real trip posts the 'lane circuit breaker'
  defer comm at attempt N on the offending card.

spec_coverage:
  - item: "circuit breaker in staged-lane claim path (runner-agent executor_defer_reason / _staged_lane_defer area + board-api card state)"
    status: done
    note: "_lane_circuit_reason wired into _claimable (both opencode routes, after _staged_lane_defer) + executor_defer_reason; defer comm is the board-visible state via note_defer"
  - item: "N>=3 consecutive same-failure_reason failures (missing_artifact, unverified_exit, tool_denial, mutating_command, verifier_peek) stop claiming + stamp 'lane circuit breaker: N consecutive <reason> failures — held for review'"
    status: done
    note: "LANE_BREAKER_N=3, LANE_BREAKER_REASONS exact spec set, exact message format; LaneCircuitBreakerTest covers trip/below-threshold/mixed-reason"
  - item: "reset counter on verifier_pass or manual retry"
    status: done
    note: "verifier_pass/artifact_landed breaks streak; RETRY_REARM_TEXTS comms triggers tip-watermark forgiveness"
  - item: "mirror transient-defer pattern (no attempt burned)"
    status: done
    note: "claimable returns '' with reason — identical to _staged_lane_defer holds"
  - item: "board-api card state"
    status: partial
    note: "no new board-api field — defer comm + awaiting escalation IS the board-visible state; counter derives from lane_gate ledger + per-host watermark (attempt-3 evaluation, kept)"
  - item: "evaluate excluding infra-flake reasons from lane_gate review() safety-critical count or bounding review window — breaker alone may suffice"
    status: done
    note: "chose breaker-only; review() unchanged, rationale in jobs yml + attempt-3 outcome"
  - item: "unit tests in tests/board/test_executor_contract.py or new test file"
    status: done
    note: "LaneCircuitBreakerTest 9 cases, all green on this merge"
  - item: "live check = dryrun2-style storm can't recur"
    status: partial
    note: "unit-verified hold path; live recurrence is observational post-merge (deploy via runner-tooling sync, not this dispatch)"

lessons:
  - "This card has now had 3 unmerged implementation branches — when a spec'd card re-dispatches, FIRST check `git branch -r | grep <slug>` and cherry-pick the newest verified variant instead of re-implementing; merge-sweep test-gate holds on environmental failures (fleet devin cap held by the dispatch session itself) look like code failures in comms."
  - "runner-tooling.manifest.json pins sha256 of the MERGED runner-agent.py — after cherry-pick/auto-merge, recompute sha256sum of the result; neither parent's pin is valid."
  - "tests/board/test_runner_agent_lane.py StartTaskLaneTest + test_runner_defer_spam queued-card test fail environmentally inside a dispatch session (fleet devin concurrency cap / live board-api) — verify against pre-change file before treating as regression."
