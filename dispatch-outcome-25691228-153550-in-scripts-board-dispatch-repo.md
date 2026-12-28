# Dispatch outcome — opencode-lane-mcp-allowlist-envelope-plumbing

Card: `opencode-lane-mcp-allowlist-envelope-plumbing` (OPS-3530 Phase 3 plumbing)
Branch: `dispatch/25691228-153550-in-scripts-board-dispatch-repo`

## What changed

- `scripts/board/dispatch_repos.py`
  - `_lane_envelope_plan` now writes
    `env.mcp_allowlist = prof.mcp.allowed ∩ stage-mcp_tools`
    (profile order preserved) instead of the Phase-2 hardcoded `[]`.
    Stage tools come from a new `STAGED_LANE_MCP_TOOLS` /
    `_staged_stage_mcp_tools()` mirror of `lane_gate.LANE_MCP_TOOLS` /
    `STAGES[*].mcp_tools` (S0 admits none; S1–S5 admit the full lane
    set). Profiles with `mcp.allowed: []` (doc-draft,
    paid-frontier-report) still stage `[]`.
  - `lane_envelope_queue_staged` signature updated: the allowlist must
    equal the queue-staged derivation recomputed from the profile yaml
    (fallback: every entry within `STAGED_LANE_MCP_TOOLS` when the
    profile can't be read), so a hand-narrowed author allowlist can't
    inherit the classifier signature and get voided by the stall sweep.
  - `STAGED_LANE_PROFILES` comment updated: the three MCP-needing
    profiles stay OUT until per-profile approval; the plumbing no
    longer blocks them, the admitted-set check does.

- `scripts/board/runner-agent.py`
  - `prepare_profile_dispatch`: for non-remote profiles `mcp_ok` is now
    "every allowlisted tool is in the profile's `mcp.allowed`" (was
    `== []`). Remote-read (`ops-remote-read`) bound unchanged
    (non-empty + `mcp_debug`). `check_envelope` already re-verifies
    allowlist ⊆ profile `mcp.allowed`; `lane_gate.admit()` re-verifies
    ⊆ stage `mcp_tools` at claim.
  - `S3_STAGED_PROFILES` comment + refusal message updated.

- Tests
  - `tests/board/test_lane_envelope_staging.py`: new
    `test_mcp_allowlist_is_profile_allowed_narrowed_to_stage` — staged
    ops-readonly envelope carries the full profile ceiling, all entries
    within the declared stage's `mcp_tools`, queue-staged signature
    still recognizes it, and a hand-narrowed allowlist does not.
  - `tests/board/test_executor_contract.py`: new
    `test_non_remote_allowlist_must_stay_within_profile_ceiling` —
    subset passes, lane-legal-but-not-in-profile tool fails,
    non-list fails; stale comment on the gs-capture-eval hold updated.

## Candidate-profile verification

Ran every `evals/opencode-lane/profiles/*/profile.yml` through
`lane_gate`: all 14 profiles have `mcp.allowed ⊆ LANE_MCP_TOOLS` AND
`⊆ mcp_tools` for every stage they declare. The three held candidates:

- `gs-capture-eval` — 5 GS-eval tools ⊆ `GS_EVAL_MCP_TOOLS` ⊆ lane set, stages S1–S3 all permit.
- `info-find` — 5 SSOT/doc tools ⊆ `READONLY_MCP_TOOLS`, stage S1.
- `mddb-sequence` — 8 read-only tools ⊆ `READONLY_MCP_TOOLS`, stages S1–S3.

No profile edits needed — admission is now purely the per-profile
approval cards (add to `STAGED_LANE_PROFILES` + `S3_STAGED_PROFILES`).

## Verification

- `pytest tests/board/test_lane_envelope_staging.py
  tests/board/test_executor_contract.py
  tests/board/test_dispatch_lane_stall.py` — 230 passed.
- `pytest` over the adjacent envelope/lane suites
  (lane_routing_consistency, queue_starvation, stalled_claim_lifecycle,
  executor_capability_floor, dispatch_close_out, runner_agent_reconcile,
  devnest opencode_profiles + lane_gate) — 394 passed.

## Notes / non-goals

- `scripts/board/board_views.py` author-facing staged-envelope builder
  still writes `mcp_allowlist: []` — still a legal narrowing under the
  new subset rule; widening it is a separate decision.
- The held profiles are NOT admitted by this change —
  `STAGED_LANE_PROFILES`/`S3_STAGED_PROFILES` unchanged. Each needs its
  own approval card (per OPS-3530 phase plan).

spec_coverage:
  - item: "_lane_envelope_plan: env.mcp_allowlist = prof.mcp.allowed filtered to lane_gate-permitted tools for the stage (was hardcoded [])"
    status: done
    note: dispatch_repos.py — STAGED_LANE_MCP_TOOLS mirror + _staged_stage_mcp_tools; mcp_allow computed from prof.mcp.allowed ∩ stage tools
  - item: "runner-agent.prepare_profile_dispatch: mcp_ok for non-remote profiles = every allowlisted tool in profile mcp.allowed (was ==[])"
    status: done
    note: runner-agent.py — subset check against prof.mcp.allowed; remote-read bound unchanged
  - item: "Verify each candidate profile's tools are within LANE_MCP_TOOLS/stage mcp_tools"
    status: done
    note: all 14 profiles checked programmatically — zero violations; gs-capture-eval/info-find/mddb-sequence all clean
  - item: "Update tests/board/test_lane_envelope_staging.py + test_executor_contract.py"
    status: done
    note: one new test each + stale-comment fix; 624 related tests pass

lessons:
  - lane_envelope_queue_staged's classifier signature must track every field _lane_envelope_plan writes — changing mcp_allowlist from [] to a derived list silently broke the ==[] check until the signature was taught to recompute the derivation.
  - check_envelope already enforces allowlist ⊆ profile mcp.allowed (profile_denied_tool), so prepare's mcp_ok only needs the same subset predicate — the two gates cover profile-bound vs stage-bound respectively.
