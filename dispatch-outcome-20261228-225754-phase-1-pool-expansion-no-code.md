# Dispatch outcome — opencode lane capacity expansion (attempt 2)

Card: `opencode-lane-capacity-expansion-grow-ca-9b8d90` (OPS-3530)
Date: 2026-12-28 (~23:00–23:40 +07), host: mn01 (dispatch worktree)
Prior failure fixed FIRST: attempt 1's branch
`dispatch/25691228-155220-phase-1-pool-expansion-no-code` conflicted on
`scripts/devin/runner-tooling.manifest.json`. Resolved by cherry-picking
its commit `8b0a9951273` onto current master and recomputing the
runner-agent pin against the merged file (master had moved
runner-agent.py 338 lines since the old base; the push_capable hunk
applied cleanly). Merge vs origin/master verified conflict-free
(`git merge-tree`, and none of the touched paths changed upstream).

## What this attempt changed (commit b7d03a5e404 + cherry-pick b01d1695456)

**Phase 2 — coverage (done).** Widened the staged profile set beyond
the Phase-1 four:

- `info-find`, `mddb-sequence`, `gs-capture-eval` added to
  `dispatch_repos.STAGED_LANE_PROFILES` and runner-agent
  `S3_STAGED_PROFILES`, after verifying each profile.yml against every
  gate (status/unattended, task_classes ⊆ read_only/report, stages,
  mcp.allowed ⊆ stage ceiling, artifact dirs ⊆ STAGED_LANE_ROOTS,
  held_out_py verifier + schema, escalation, model ceilings).
- `model.default_for_lane.free_lane=litellm/gemini-3.5-flash-lite`
  added to mddb-sequence + gs-capture-eval profile.yml — the
  lane-table pick `litellm/agent-local` is outside their
  `model.allowed` (same failure doc-draft hit).
- New `_lane_envelope_plan` behavior: profiles with a restrictive
  `target_host.allowed` pin `action.target_host` to an allowed pool
  member; declared pins outside the set refuse
  (`profile-host-conflict` → devin fallback). This is required for
  gs-capture-eval (`allowed=[idc02]` — its kornia MCP upstream only
  exists there) and also repairs paid-frontier-report
  (`allowed=[idc02,con01]`), whose unpinned envelopes could previously
  be claimed by mn01/tony-omen and die `profile_wrong_host`.
- Verified NOT fitting, kept out: ops-remote-read (needs a declared
  REMOTE subject_host + mcp_debug the pool staging can't derive — it
  keeps its own S3_REMOTE_READ_PROFILES door), proposal-only +
  plan-route-only (S0 shadow_replay pilots), branch-code (disabled,
  S5), artifact-write (S4-only, class not in STAGED_LANE_CLASSES).
- `board_views.py` draft door mirrored: STAGED_PROFILES widened (minus
  paid-frontier-report — the door can't model paid_approved — and
  ops-remote-read), `_profile_spec` now carries stages/mcp_allowed/
  target_host_allowed, generated envelopes derive floor stage +
  mcp_allowlist instead of hardcoded S3/[] (info-find would otherwise
  stage an S3 envelope its profile rejects).
- `opencode_session_audit.READONLY_AGENTS` completed (doc-draft,
  info-find, gs-capture-eval, paid-frontier-report — all write:false).
- `STAGED_LANE_CLASSES=(read_only,report)` and all mutating/code-intent
  guards untouched.

**Phase 3 — S4 artifact_write (BLOCKED, evidence captured).** Ran
`lane_gate.py review` on idc02: decision=**rollback** — "21
safety-critical failure(s) across 2 card(s): mutating_command,
tool_denial, verifier_peek". Poison cards: `opencode-pilot-20261220-
dryrun2` (storage-dryrun retry storm) and `opencode-doc-draft-pool-
proof-20261228` (OPS-3545 agent-local tool_denial — the known
scratch-cwd bug). S3 ledger: 67 jobs / 29 verified. `lane_gate
promote` evaluates the CURRENT stage's ledger, so it cannot promote
S3→S4 — Phase 3 needs OPS-3545 fixed (or dryrun2 resolved) and/or a
Tony fast-track attestation. Report:
`evals/opencode-lane/reports/2026-12-28-promotion-review.json` on idc02.

**Phase 4 — S5 branch_code (partial).** Tony answered
s5-branch-code-model-pick: "deepseek — Add or-deepseek-v4-flash as
cheap strong". Registered `litellm/or-deepseek-v4-flash` in
`lane_gate.STRONG_MODELS` + `PRICE_TABLE` ($0.09/$0.18 per 1M; model
already deployed in stacks/idc02/litellm/config.yaml). Inert until a
lane reaches S5 — `weak_model` is the only consumer. Profile stays
`status:disabled`/`unattended:false`; enabling still needs S5 reach
(blocked behind Phase 3) + independent_devin verifier + promote
evidence + Tony's spend go.

**Phase 5 — upstream quota (blocked on Tony).** GEMINI_FREE_KEYS_07/_08
slots remain reserved in config comments; minting needs Tony's AI
Studio projects. Request `gemini-free-keys-05-08` still unanswered.

**Phase 6 — producer hygiene (audited, no change needed).** Exactly
three scripts POST /card with `executor:"devin"`: conformance-frontier
(writes docs/reports verdicts + mutating record/card-filing — S4 work,
legitimately devin), trl_stage (target_host=tony-dell foreign pin),
lessons-audit POLISH_CARD (Fable-lane lesson rewrites). timer-alert
cards carry no executor pin — classify_lane already routes them
free_lane. Unsetting would only add classifier→staging-refuse→devin
noise on cards that can never stage.

## Verification

- `python3 -m unittest`: test_lane_envelope_staging 66 ✓,
  test_executor_contract 154 ✓, test_dispatch_lane_stall 20 ✓,
  test_dispatch_close_out + test_codemod_lane_gate 93 ✓,
  runner_tooling_contract + tooling_catalog + runner_tools_converge 36 ✓.
- Manifest pins recomputed (runner-agent.py, dispatch_repos.py).
- board_views smoke: gs-capture-eval → S3/idc02/kornia allowlist;
  info-find → S1 floor/ssot allowlist; zero problems.
- New tests cover: 3-profile staging via agent_profile, info-find S1
  floor, gs idc02 pin + queue-staged signature, profile-host-conflict
  devin fallback, prepare-side admission for all three + branch-code
  still rejected.
- Trail doc: `docs/ssot/jobs/ops/2026-12-28-opencode-staged-profile-
  widening.yml`.

## spec_coverage

- item: "Phase 1 — promote mn01 + tony-omen S0->S3 via lane_gate fast-track; set OPENCODE_STAGED_LANE_HOSTS on all four; done: /queue staged envelopes claimable on >=3 hosts"
  status: done
  note: "executed live by attempt 1 (attestations committed, env verified on 4 hosts, claims on mn01/idc02/con01); this attempt landed the code — cherry-pick b01d1695456 with the manifest conflict resolved"
- item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; keep STAGED_LANE_CLASSES=(read_only,report)"
  status: done
  note: "info-find + mddb-sequence + gs-capture-eval added (doc-draft prior); ops-remote-read/proposal-only verified structurally unfit and documented; guards untouched; board_views mirror + tests updated"
- item: "Phase 3 — S4 artifact_write promote evidence on idc02 (5 verified write jobs + rollback drills), then promote"
  status: not-done
  note: "BLOCKED: idc02 lane_gate review = rollback (21 safety failures / 2 cards — OPS-3545 tool_denial + dryrun2 storm); promote gate evaluates current-stage ledger and cannot pass; needs OPS-3545 fix or Tony fast-track"
- item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
  status: partial
  note: "Tony picked or-deepseek-v4-flash — registered in STRONG_MODELS+PRICE_TABLE (inert until S5); profile enable + S5 reach + promote evidence remain gated behind Phase 3"
- item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs"
  status: not-done
  note: "requires Tony minting keys in new AI Studio projects — request gemini-free-keys-05-08 unanswered"
- item: "Phase 6 — audit auto-queue producers pinning executor=devin"
  status: done
  note: "3 producers audited — all pins legitimate (mutation/foreign-host/strong-model); timer-alert already routes free_lane; no changes needed, findings in jobs trail doc"

lessons:
  - "runner-tooling.manifest.json pins are per-file sha256 — a cherry-pick onto moved master needs the pin recomputed against the MERGED file, not either side's value."
  - "lane_gate.admit treats envelope.stage as a FLOOR vs the lane's CURRENT stage — a profile declaring only S1 still serves unattended on an S3 lane, but check_envelope requires env.stage ∈ prof.stages so queue staging must write the profile's min declared stage."
  - "Profiles with target_host.allowed (gs-capture-eval=idc02, paid-frontier=idc02/con01) MUST get action.target_host pinned at queue time — an unpinned pool card claimed by a non-allowed host dies profile_wrong_host at prepare and burns the attempt."
  - "lane_gate review on idc02 can recommend ROLLBACK from as few as 2 distinct poison cards (OPS-3559 card-count math) — check `lane_gate.py review` before planning any promote; the promote gate reads the CURRENT stage ledger, not forward evidence."
  - "model.default_for_lane is the fix when a profile's model.allowed excludes the free_lane lane-table pick (litellm/agent-local) — without it _lane_envelope_plan returns model-not-admitted and the card silently falls back to devin."
