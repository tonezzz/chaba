# Dispatch outcome — opencode-lane-card-circuit-breaker

## What changed

Per-card circuit breaker on the staged-lane claim path, committed as
`5a53ee48a03` on `dispatch/20261228-172737-add-a-circuit-breaker-to-the-s`
(6 files, +434/-11):

- `scripts/board/runner-agent.py` — new `_lane_breaker_defer()` +
  helpers (`_lane_ledger_recs` mtime-cached ledger read, `_ledger_at`,
  `_comms_latest_rearm`). Scans the lane_gate metrics ledger
  (`~/.local/state/opencode-lane/metrics.jsonl`) newest-first for the
  card's records: `LANE_BREAKER_MIN` (env `RUNNER_LANE_BREAKER_MIN`,
  default 3) consecutive same-base-reason failures in
  {missing_artifact, unverified_exit, tool_denial, mutating_command,
  verifier_peek} returns the hold reason
  `lane circuit breaker: N consecutive <reason> failures — held for
  review (...)`. Wired into `_claimable` ahead of `_staged_lane_defer`
  on BOTH opencode routes (declared `executor=opencode` and implicit
  `lane→LANE_MODELS` routing) and mirrored in `executor_defer_reason`,
  so `claim_pass` posts the board-visible defer comm via the existing
  `note_defer(card, "executor", …)` path — no attempt burned, debounced
  per reason like every other defer. Pool-scoped identically to
  `_staged_lane_defer` (only pool-routed envelopes on pool-member hosts
  touch the ledger). Streak resets on a `verifier_pass` record or a
  deliberate re-arm comms (`RETRY_REARM_TEXTS`, board-api UTC+7 stamps
  converted to UTC for the compare).
- `scripts/devnest/lane_gate.py` — `review()`'s hard-rollback
  safety-critical `bad` count now excludes `_infra_failure()` records.
  Chose this over bounding the review window: it is a ~4-line change,
  consistent with the existing `_executed` gate philosophy (provider/
  routing deaths are infra, not stage evidence), and the breaker is the
  primary fix anyway since storms stop accruing records.
- `scripts/devin/runner-tooling.manifest.json` — runner_agent sha256
  pin bumped (enforced by test_runner_tooling_contract).
- Tests: `tests/board/test_executor_contract.py::LaneCircuitBreakerTest`
  (9 cases) + `tests/devnest/test_lane_gate.py::
  test_infra_flake_excluded_from_safety_rollback`.
- Trail doc: `docs/ssot/jobs/devnest/2026-12-28-opencode-lane-card-circuit-breaker.yml`.

## Second spec item — evaluated

"Exclude infra-flake reasons from review()'s safety-critical count OR
bound the review window — evaluate which is smaller; the breaker alone
may suffice." Done BOTH minimally: breaker implemented (required), and
the infra-flake exclusion chosen because it is strictly smaller and
safer than window-bounding (which would change promote-gate semantics
for every stage). `_infra_failure` records were already excluded from
`evidence`/`aggregate` via `_executed`; the `bad` list was the one
place they could still force rollback — now consistent.

## Verification

- `test_executor_contract.py`: 158 passed (incl. 9 new breaker cases).
- `test_lane_gate.py` + `test_opencode_profiles.py`: 184 passed.
- Runner-agent-adjacent batch (defer/routing/retry/lane-envelope/
  claim-gates/card-run + 18 more files): all pass except failures that
  reproduce IDENTICALLY on the clean tree — environmental (live devin
  fleet rate-limit/hold state on this host, OPENCODE_LANES=1 exported
  in the session env, one pre-existing defer-spam and gpu-props
  failure). Verified via `git stash` A/B on each failing file.
- Live check (dryrun2-style storm can't recur): NOT run — needs a
  deployed runner-agent on a lane-pool host plus a storming card; the
  first real trip posts `… defers: lane circuit breaker: N consecutive
  <reason> failures — held for review` on the card. Deploys via the
  normal runner-tooling sync (repo-sync/self-update/ansible) — no unit
  install needed, runner-agent.py is a content-pinned fleet tool.

## spec_coverage

```yaml
spec_coverage:
  - item: "circuit breaker in staged-lane claim path (executor_defer_reason / _staged_lane_defer area)"
    status: done
    note: "_lane_breaker_defer wired into _claimable before _staged_lane_defer on both opencode routes + executor_defer_reason mirror"
  - item: "+ board-api card state"
    status: done
    note: "no board-api change needed — defer comm via note_defer->/comment is the board-visible state; card YAML untouched (API flock safe)"
  - item: "N>=3 consecutive opencode-executor failures with same failure_reason (missing_artifact, unverified_exit, tool_denial, mutating_command, verifier_peek) -> stop claiming + defer comm 'lane circuit breaker: N consecutive <reason> failures — held for review'"
    status: done
    note: "LANE_BREAKER_MIN=3 default (RUNNER_LANE_BREAKER_MIN); streak = consecutive same-base-reason records for the card, executor=opencode only"
  - item: "reset counter on verifier_pass or manual retry"
    status: done
    note: "verifier_pass record breaks streak scan; RETRY_REARM_TEXTS comms newer than streak records bound count to post-retry failures"
  - item: "mirror transient-defer pattern (no attempt burned)"
    status: done
    note: "claimable returns '' so no claim POST; note_defer debounce identical to other executor defers"
  - item: "consider excluding infra-flake reasons from lane_gate review() safety-critical count or bounding review window — evaluate which is smaller"
    status: done
    note: "chose exclusion: review() bad-list now skips _infra_failure records; window-bounding rejected as larger semantic change"
  - item: "unit tests in tests/board/test_executor_contract.py or new file"
    status: done
    note: "LaneCircuitBreakerTest 9 cases + lane_gate infra-flake review test; all green"
  - item: "live check = dryrun2-style storm can't recur"
    status: partial
    note: "code path verified by unit tests; live verification requires deployed runner on a pool host — first real trip will show the defer comm on the card"
```

## Lessons

- runner-agent.py is content-pinned in `scripts/devin/runner-tooling.manifest.json` — any edit MUST bump the `runner_agent` sha256 in the same commit or test_runner_tooling_contract fails.
- `oc_profiles_module()` is NOT cached — every call re-exec_module's opencode_profiles+lane_gate; the breaker adds one more call per staged card per claim pass (same cost class as the existing _staged_lane_defer probe; ledger file reads ARE mtime-cached).
- Comms `at` stamps are UTC+7 naive ('%Y-%m-%d %H:%M') while lane ledger `at` is UTC ISO — cross-store time compares need the +7 conversion or re-arms look infinitely old.
- tests/devnest/test_lane_gate.py::Admit fails if OPENCODE_LANES=1 is exported in the test env — run with `env -u OPENCODE_LANES`.
- The lane ledger is per-host state: the breaker trips per claiming host (bounded 3×pool-size worst case); cross-host storm aggregation would need shared state — documented as a known limit in the job note.
