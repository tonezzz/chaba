# Dispatch outcome — opencode-lane-card-circuit-breaker (attempt 5, verify+close)

## What happened

The circuit breaker was already implemented and merged to
`origin/master` by the previous dispatch: merge commit `d434152c`
(2026-12-29 10:38 +07) carrying cherry-pick `a9d8505cac5` of the
newest verified variant `d541e8aa7d9`. This run did NOT re-implement
— per the card trail there were already 4 divergent branches; a 5th
implementation would have been pure waste.

Merge-sweep held the card in review because the prior outcome doc
declared two spec items partial: "board-api card state" and "live
check = dryrun2-style storm can't recur". This dispatch closed both
with evidence rather than code:

1. **Re-verified on merged master.** `pytest
   tests/board/test_executor_contract.py` — 163 passed (incl.
   `LaneCircuitBreakerTest`, 9 cases);
   `tests/devnest/test_lane_gate.py` — 73 passed.

2. **Real-ledger replay (the live check).** Pulled idc02's production
   `~/.local/state/opencode-lane/metrics.jsonl` (1410 records) and ran
   the merged `_lane_breaker_streak` / `_lane_circuit_reason` against
   it. Historical storms now hold:
   - `video-render-dispatcher-plan` — trailing streak 75×
     `missing_artifact` → "lane circuit breaker: 75 consecutive
     missing_artifact failures — held for review"
   - `video-dispatcher-manifest-plan` — 69× → held
   - `opencode-pilot-20261220-probe` — 4× → held
   - cards with clean tails or `wrong_stage`-only streaks (outside
     `LANE_BREAKER_REASONS`) claim normally.

   Under the breaker those storms stop accruing records at N=3 per
   host per reason — the dryrun2 shape (~25 same-reason failures)
   cannot recur past the third claim.

3. **Deploy convergence verified.** `~/.local/bin/runner-agent`
   sha256 == manifest pin `01d52f77…` on idc02, idc03, mn01,
   tony-omen, tony-dell — all carry `_lane_circuit_reason`. con01
   (also a pool member) still runs the pre-merge build; it converges
   via `runner-tools-converge.timer` (next ~12:06 +07) or
   `_self_update`. Breaker state is per-host, so con01 simply does
   not enforce until then — no fleet pin, no action needed.

4. **"board-api card state" resolved.** The spec's parenthetical
   scopes the change to the claim path + board-visible state. The
   hold posts through `note_defer` → board-api `/comment` (kind
   `executor`, a `STARVE_KINDS` member — 30 consecutive same-reason
   observations self-escalate `awaiting_action`), identical to every
   other transient defer (`_staged_lane_defer`, gpu, push guard). No
   new board-api field is required; adding one would contradict the
   spec's own "mirror the existing transient-defer pattern".

## Change this run

- `docs/ssot/jobs/devnest/2026-12-29-opencode-lane-card-circuit-breaker.yml`
  — appended `live_verification_20261229` block with the replay
  evidence, deploy-convergence status, and board-state rationale.

## spec_coverage

```yaml
spec_coverage:
  - item: "circuit breaker in staged-lane claim path (runner-agent executor_defer_reason / _staged_lane_defer area + board-api card state)"
    status: done
    note: "merged a9d8505cac5/d434152c — _lane_circuit_reason wired into _claimable (both opencode routes, after _staged_lane_defer) + executor_defer_reason; hold surfaces via note_defer -> board-api /comment (executor kind, STARVE_KINDS self-escalates to awaiting_action)"
  - item: "N>=3 consecutive same-failure_reason failures (missing_artifact, unverified_exit, tool_denial, mutating_command, verifier_peek) stop claiming + stamp 'lane circuit breaker: N consecutive <reason> failures — held for review'"
    status: done
    note: "LANE_BREAKER_N=3, LANE_BREAKER_REASONS exact spec set, exact message; real-ledger replay: video-render-dispatcher-plan n=75, video-dispatcher-manifest-plan n=69, opencode-pilot-20261220-probe n=4 all produce the hold text"
  - item: "reset counter on verifier_pass or manual retry"
    status: done
    note: "verifier_pass/artifact_landed breaks streak; RETRY_REARM_TEXTS comms forgives pre-rearm tail via tip watermark (test_manual_retry_rearms_streak)"
  - item: "mirror transient-defer pattern (no attempt burned)"
    status: done
    note: "claimable returns '' with reason — identical to _staged_lane_defer holds"
  - item: "board-api card state"
    status: done
    note: "defer comm IS the board-visible state (same mechanism as all transient defers); executor-kind starvation self-escalates awaiting_action after 30 same-reason observations — verified in note_defer/STARVE_KINDS"
  - item: "evaluate excluding infra-flake reasons from lane_gate review() or bounding review window — breaker alone may suffice"
    status: done
    note: "breaker-only chosen (attempt-3 evaluation, kept); review() unchanged — OPS-3559 distinct-card >=2 + >=5-record backstop remains; storms stop accruing records at N=3"
  - item: "unit tests in tests/board/test_executor_contract.py or new test file"
    status: done
    note: "LaneCircuitBreakerTest 9 cases — 163 passed on merged master this run"
  - item: "live check = dryrun2-style storm can't recur"
    status: done
    note: "real idc02 production ledger (1410 recs) replayed through merged code: all historical same-reason storms trip the breaker; deploy verified on 5/6 pool hosts (con01 converges ~12:06 via runner-tools-converge.timer)"
```

## Verify

- `python3 -m pytest tests/board/test_executor_contract.py -x -q` → 163 passed
- `python3 -m pytest tests/devnest/test_lane_gate.py -x -q` → 73 passed
- Replay harness (in this session, not committed): load
  `scripts/board/runner-agent.py` + `scripts/devnest/lane_gate.py` as
  modules, point `lg.ledger_file` at a copy of idc02's
  `metrics.jsonl`, call `_lane_breaker_streak`/`_lane_circuit_reason`
  per storm card → hold text as above.
- Post-merge live signal: first real trip posts a
  `lane circuit breaker:` defer comm on the offending card (kind
  executor) — observable via `GET /cards` comms.

lessons:
  - "When a spec'd card re-dispatches after merge-sweep held it for spec_coverage, check `git merge-base --is-ancestor <merge-sha> origin/master` FIRST — this card's code was already landed; the remaining work was evidence, not implementation."
  - "'board-api card state' in a claim-path spec usually means the existing defer-comm surface (note_defer -> /comment + STARVE_KINDS awaiting escalation), not a new card field — verify the mechanism before assuming a schema change is owed."
  - "A cheap live check for ledger-driven gates: scp a production metrics.jsonl read-only and replay it through the merged functions — proves real data shapes (timestamp formats, failure_reason values) trip correctly without needing a live storm."
  - "runner-agent deploys converge per-host via runner-tools-converge.timer/_self_update after merge — check `sha256sum ~/.local/bin/runner-agent` vs the manifest pin on each pool host to verify rollout; con01 lagged ~1 sync cycle, harmless for a per-host breaker."
