# Dispatch outcome — queue-lane-envelope-devin-fallback

## What changed

- `scripts/board/dispatch_repos.py`
  - `lane_envelope_plan` refactored into `_lane_envelope_plan` returning
    `(plan, reason)` — every `return None` branch now carries a slug
    (`lane-not-opencode`, `author-envelope`, `foreign-host-pin`,
    `foreign-subject-host`, `foreign-repo`, `profile-not-staged`,
    `profile-unavailable`, `stage-not-admitted`, `task-class-rejected`,
    `no-task-class`, `mutating-intent`, `artifact-rejected`, `no-model`,
    `model-not-admitted`, `verifier-missing`, `escalation-missing`,
    `bad-max-retries`, `no-allowed-paths`). Public `lane_envelope_plan`
    keeps its `dict | None` signature.
  - New `lane_envelope_fallback(card, lane, repo_root)` →
    `{"executor": <declared or "devin">, "reason": <slug>}` or `None`.
    Fires only for `type=dispatch` + resolved `lane=free_lane` + no
    staged plan + no author `lane_envelope` + no `agent_profile`/`profile`
    outside `STAGED_LANE_PROFILES` + no `action.model` that fails
    `model_valid_for_executor(devin)`. Host/subject/repo/task_class/
    artifact pins are deliberately NOT lane evidence — executor=devin
    honors host pins and ignores lane-contract fields.
  - `REPO_TESTS["chaba"]` merge-gate command gained
    `tests/board/test_lane_envelope_staging.py` (the fixed gate list
    would otherwise give the new tests no evidence).
- `scripts/board/board-api.py` — `_apply_classify_at_queue`: when the
  staging plan returns None it calls `lane_envelope_fallback`; on a hit
  it sets `action.executor` and posts
  `lane_envelope not staged (<reason>) — fell back to executor=<ex>`.
- `tests/board/test_lane_envelope_staging.py` — new
  `LaneEnvelopeFallbackTest` (one test per None-reason branch, incl.
  crafted profile.yml variants for the profile-content guards) and
  `QueueEnvelopeFallbackQueueTest` (queue end-to-end + claimable on an
  OPENCODE_LANES host). Updated hold expectations for mutating,
  foreign-host-pin, foreign-repo, foreign-subject-host, artifact, and
  non-staged-profile cases.
- `tests/board/test_queue_time_classify.py` — two expectations updated:
  host-pin and oversized-prompt free_lane cards now pin executor=devin.
- `docs/ssot/jobs/devnest/2026-12-06-free-lane-devin-fallback.yml` —
  design/ops trail.

## Result

free_lane cards that can't stage a valid opencode envelope no longer
sit held at claim indefinitely — the queue pins `executor=devin`
automatically (the documented manual escape hatch), unless the card
carries lane evidence (author-staged envelope, exotic agent_profile,
opencode-namespace model pin, non-free_lane). The runner-agent claim
hold is unchanged and remains the safety net.

## Verification

- `pytest tests/board/test_lane_envelope_staging.py
  tests/board/test_queue_time_classify.py` — 113 passed.
- `pytest` on the affected regression subset (queue_starvation,
  executor_contract, board_api_mutations, waiting_cards,
  dispatch_close_out, merge_sweep, stalled_claim_lifecycle,
  runner_agent_lane/launchd, codemod_lane_gate, runner_defer_spam) —
  470 passed.
- Full `tests/board` run: one unrelated pre-existing failure
  (`test_control_pane_projection.py::test_pane_implemented_on_board_page`
  — `stacks/web/public/apps/board2/index.html` is not tracked in this
  worktree; fails on a clean checkout too).
- Manual smoke: `lane_envelope_fallback` returns devin for
  mutating/foreign-pin/foreign-repo cases, None for exotic profile,
  litellm model pin, paid_frontier, and staged cards.

lessons:
- REPO_TESTS is a fixed file list — new board test files must be added
  there or the merge gate never runs them.
- "Lane evidence" for the fallback = executor/lane_envelope/
  agent_profile/model-namespace; host/subject/repo/task_class/artifact
  pins are constraints executor=devin honors or ignores safely.
- tests/board/test_control_pane_projection.py fails in dispatch
  worktrees (generated board2/index.html untracked) — pre-existing,
  not a regression signal.
