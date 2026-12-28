# Dispatch outcome — doc-draft-agent-local-tool-denial-fails-a90740

## What was found

Root cause confirmed exactly as hypothesized: `litellm/agent-local` runs
from `opencode_profiles.instruction_free_cwd()`'s scratch cwd
(`/tmp/opencode-lane-cwd/<run>` — only `scripts/` + `evals/` symlinked,
deliberate per OPS-1363). `docs/` is not linked, so doc-draft's
repo-read contract is unreachable; the agent's probes hit
`external_directory` denials and `classify_failure_reason()` returns
`tool_denial` before the verifier/landed checks — verdict=pass +
artifact_landed=true still exits 1.

The primary fix (option 2) was already landed on master by card
`opencode-lane-profile-model-routing` (commit `e6f4917b26d`,
2026-12-28 17:44 +0700 — *after* the 16:09/16:12 failing proof runs):
`doc-draft.model.default_for_lane.free_lane = litellm/gemini-3.5-flash-lite`.
Non-agent-local models keep the real worktree cwd. Verified live: the
r2 proof card `opencode-doc-draft-pool-proof-20261228-b` ran staged on
mn01 with the gemini pin — exit=0, verifier pass (5/5 checks),
tool_denials=0, artifact landed, card verified done.

## What this dispatch changed

Residual hole closed (option 2 completion): `litellm/agent-local` was
still in doc-draft `model.allowed`, so an explicit `action.model` pin
could still stage a guaranteed-fail scratch-cwd run. Removed it — a pin
now resolves `model-not-admitted` at `_lane_envelope_plan` → devin
fallback instead of a doomed lane run.

- `evals/opencode-lane/profiles/doc-draft/profile.yml` — removed
  `litellm/agent-local` from `model.allowed` with rationale comment.
- `docs/kb/opencode-lane-model-notes.md` — appended the scratch-cwd /
  tool_denial finding + the "repo-read profiles must not allow
  agent-local" rule.

Options 1, 3, 4 not taken: symlinking `docs/` into the scratch cwd
doesn't stop a wandering agent's first probe from denying (denials
fail closeout regardless); weakening the tool_denial signal needs a
deliberate decision (denials exist to catch sandbox probing); dropping
doc-draft from the staged set is unnecessary now that the proven model
is the default.

## Verification

- `python3 -m pytest tests/board/test_lane_envelope_staging.py
  tests/devnest/test_opencode_profiles.py
  tests/devnest/test_doc_draft_verify.py` — 185 passed; 1 pre-existing
  failure (`IndependentReview::test_bad_finalization_does_not_hide_
  safety_rollback`) reproduces on clean HEAD, unrelated.
- Live resolution check: unpinned doc-draft free_lane card →
  `litellm/gemini-3.5-flash-lite`; `action.model=litellm/agent-local`
  pin → plan refused `model-not-admitted`.
- Done-condition: "a staged doc-draft card on a pool host exits 0 with
  verdict=pass" — already demonstrated by
  `opencode-doc-draft-pool-proof-20261228-b` on mn01 (exit=0,
  verdict=pass, artifact_landed, card verified).

spec_coverage:
  - item: "Root-cause the tool_denial-on-verified-pass failure"
    status: done
    note: "scratch cwd lacks docs/; denials classify before verifier check — confirmed in code + run.json evidence"
  - item: "Pick one or combine options 1-4 so staged doc-draft exits 0 / or remove profile"
    status: done
    note: "option 2: default_for_lane landed earlier (e6f4917b26d) + r2 proof verified on mn01; this dispatch removes agent-local from model.allowed to close the pin hole"
  - item: "Done: staged doc-draft on pool host exits 0 verdict=pass, or doc-draft removed from staged set"
    status: done
    note: "opencode-doc-draft-pool-proof-20261228-b on mn01: exit=0, verdict=pass, tool_denials=0, artifact landed, card verified"

lessons:
  - agent-local's instruction_free_cwd scratch only links scripts/+evals/ — any profile needing repo docs/ must not allow litellm/agent-local.
  - tool_denial outranks verifier_pass in classify_failure_reason — a verified artifact still exits 1 on any sandbox probe denial.
  - default_for_lane in profile.yml is the supported way to give a profile a stronger lane pick; check git log timing — the OPS-3530 proof runs predated the fix landing.
