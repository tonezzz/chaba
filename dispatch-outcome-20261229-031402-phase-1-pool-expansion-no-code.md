# Dispatch outcome — opencode lane capacity expansion (attempt 3)

Card: `opencode-lane-capacity-expansion-grow-ca-9b8d90` (OPS-3530)
Date: 2026-12-29 (~03:15–03:45 +07), host: idc02 (dispatch worktree)
Prior failure fixed FIRST: attempt 2's merge was held twice by
`tests/board/test_claim_cycle_races.py::StartPendingCrashTest::
test_meta_json_also_recovers`. Diagnosis: load-sensitive race-test
flake, not the diff — idc02 was at load/core 1.51 when the gate ran.
Re-verified this attempt: the exact merge-gate suite
(tests/board/{dispatch_close_out,merge_sweep,executor_capability_floor,
dispatch_repos_registry,claim_order,claim_cycle_races,
runner_push_guard,worktree_gc,board_api_mutations} +
test_ssot_validate_refs) passes 326 tests / 17 subtests in ~2min, and
test_claim_cycle_races alone passed 5/5 reruns.

## What this attempt changed

No new feature code — the reviewed work from
`dispatch/20261228-225754-phase-1-pool-expansion-no-code` was
cherry-picked onto current master (`c11b0f67400`): commits
`98ff50de417` (Phase 1 host pool), `dd20ca19eee` (Phase 2 widening +
Phase 4 deepseek pick + Phase 6 audit), `8229643a6d4` (prior outcome
doc). All 16 non-outcome files verified **byte-identical** to the
reviewed branch; `git merge-tree` vs origin/master shows zero
conflicts and master has not moved since.

Fresh evidence committed: `evals/opencode-lane/reports/
2026-12-29-promotion-review.{json,md}` — today's `lane_gate review`
on idc02 (see Phase 3).

## Live re-verification (this attempt, on-host)

- **Phase 1 done-condition re-confirmed:** `stage.json`
  `current_stage=S3` on idc02 (local), mn01, tony-omen, con01 (ssh
  read); `OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen`
  present in runner-agent.service Environment on all four (systemctl
  show). Pool proof claims on 3 hosts were recorded by attempt 1.
- `~/.config/opencode/opencode.json` on idc02: `agent-local`
  re-enabled (disabled=False — the OPS free-lane-default-model card's
  fix has landed live), `or-deepseek-v4-flash` present+enabled.
- `/queue` heartbeats fresh for all 4 pool hosts.

## Phase status

- **Phase 1 — pool expansion: DONE.** Live since attempt 1; code
  (host_vars + runner-agent env drop-ins + push_capable timeout fix)
  now merge-ready on this branch.
- **Phase 2 — coverage: DONE (code).** STAGED_LANE_PROFILES +
  runner-agent S3_STAGED_PROFILES now cover doc-draft, info-find,
  mddb-sequence, gs-capture-eval (ops-remote-read/proposal-only/
  plan-route-only verified unfit and documented). "Queued read-only
  cards stop falling back to devin" is a post-merge/post-converge
  effect — runner-agent.py reaches hosts via runner-tools-converge
  after merge.
- **Phase 3 — S4 artifact_write: BLOCKED, escalated to Tony.**
  `lane_gate.py review` on idc02 (2026-12-29) = **rollback**: 21
  safety-critical failures across 2 cards in the append-only S3
  ledger — `opencode-pilot-20261220-dryrun2` (16 tool_denial + 3
  verifier_peek + 1 mutating_command, a retry storm) and
  `opencode-doc-draft-pool-proof-20261228` (1 tool_denial = the known
  OPS-3545 scoring bug; the run passed verdict+artifact). Aggregate
  verified rate 0.433 < 0.8 gate, tool_denials 34 > 0. The promote
  gate reads the CURRENT stage's ledger forever — evidence-promote
  cannot fire; only `fast-track` (operator attestation) or
  demote→requalify can advance. Board request
  `phase-3-s4-artifact-write-is-mechanicall-962689` raised with
  options + recommendation (fix OPS-3545 first, then fast-track —
  keeps false tool_denial records out of the S4 ledger the S5 review
  will read).
- **Phase 4 — S5 branch_code: PARTIAL.** Tony picked
  or-deepseek-v4-flash; registered in lane_gate STRONG_MODELS +
  PRICE_TABLE in this branch (inert until S5) and already live+enabled
  in idc02's opencode.json/litellm. Profile enable + S5 reach +
  independent_devin verifier + promote evidence remain gated behind
  Phase 3.
- **Phase 5 — upstream quota: BLOCKED on Tony.** Request
  `gemini-free-keys-05-08` still open (mint GEMINI_FREE_KEYS_07/_08 in
  new AI Studio projects). Repo config confirms flash-free group is
  _05+_06-only pending the ~07:00Z reset proof (~11h away); _07/_08
  slots reserved in config comments.
- **Phase 6 — producer hygiene: DONE.** Prior audit stands: 3
  executor=devin producers all legitimately pinned (mutation/foreign-
  host/strong-model); timer-alert already routes free_lane.

## spec_coverage

- item: "Phase 1 — promote mn01 + tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; /queue staged envelopes claimable on >=3 hosts"
  status: done
  note: "re-verified live this attempt: all 4 hosts stage.json=S3 + env present; pool claims on mn01/idc02/con01 recorded by attempt 1"
- item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; keep STAGED_LANE_CLASSES=(read_only,report)"
  status: done
  note: "doc-draft+info-find+mddb-sequence+gs-capture-eval admitted after per-profile gate verification; guards untouched; merge-ready on this branch"
- item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
  status: not-done
  note: "BLOCKED: review=rollback on poisoned append-only S3 ledger (2 cards); evidence-promote structurally cannot fire — Tony request raised for fast-track/requalify/hold path"
- item: "Phase 4 — S5 branch_code: enable profile, strong-tier model, independent verifier + promote evidence"
  status: partial
  note: "or-deepseek-v4-flash registered (Tony's pick) + live in gateway; profile enable/S5/evidence gated behind Phase 3"
- item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
  status: not-done
  note: "minting needs Tony (request gemini-free-keys-05-08 open); reset proof not due until ~07:00Z"
- item: "Phase 6 — audit auto-queue producers pinning executor=devin"
  status: done
  note: "3 producers audited — all pins legitimate; no changes needed (prior attempt, jobs trail doc)"

lessons:
  - "lane_gate promote is structurally unreachable on a poisoned append-only ledger: review() re-reads CURRENT-stage records forever and >=2 distinct cards with safety failure_reasons = permanent rollback — only fast-track attestation or demote+requalify advances the stage. Check `lane_gate.py review` BEFORE planning promote-evidence work."
  - "False-positive safety records compound across stages: OPS-3545's tool_denial scoring bug writes failure_reason=tool_denial on verdict=pass runs — every agent-local run pollutes the ledger the NEXT stage's review reads. Fix audit/scoring bugs before promoting, not after."
  - "The chaba merge test-gate suite includes load-sensitive race tests (test_claim_cycle_races) — a failure under host load (idc02 load/core >1.5) is a flake, not the diff; re-run the exact gate command before assuming your branch broke it."
  - "cherry-picking a reviewed dispatch branch onto moved master: verify per-file sha256 equality against the source branch for every touched path — cheap proof the pick is faithful when merge-tree shows no conflicts."
