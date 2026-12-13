# Dispatch outcome — opencode-lane S2 stuck promotion (OPS-2102)

Card: `opencode-lane-s2-stuck-promotion-blocked`
Branch: `dispatch/20261208-205009-found-2026-12-08-three-free-la` (2 commits, not pushed)

## What was found (corrected the card's hypothesis)

- **(a) idc02 checkout repaired.** `~/CascadeProjects/chaba` was 131 commits
  behind origin/master with zero tracked modifications (only ~79 untracked
  residue files). `scripts/git-safe-pull.sh` brought it to 0 behind, rc=0.
- **(b) The FileNotFoundError was NOT a missing incident_review file.** The
  S2 regrad epoch (`s2-opsread-regrad-01..05`, qualification_at
  2026-11-27T04:48) recorded `review_evidence_paths` into *untracked*
  `evals/opencode-lane/runs/` dirs that exist nowhere on idc02 — only two
  earlier failed attempts of job-01 survive and their sha256 don't match
  the finalized evidence. The evidence is **unrecoverable**; the hold is
  correct fail-closed behavior, not a stale-checkout bug.
- Notably, a promotion review ran 2026-11-27 20:47 and decided
  **promote S2→S3** while evidence was intact
  (`~/.local/state/opencode-lane/s2-20261127/review-S2.json`) — `promote`
  was simply never executed, and it re-runs `review()` which can no
  longer pass.

## What changed (committed on the dispatch branch)

1. `scripts/devnest/lane_gate.py` — `archive_review_evidence()` +
   `review_evidence_archive()` (state-dir `evidence/<review_id>/`), and
   `_read_review_evidence()` fallback inside `resolve_independent_reviews`;
   missing evidence now reports `review evidence missing: <path>` instead
   of bare `FileNotFoundError`. sha256 pinning unchanged.
2. `scripts/devnest/opencode_profiles.py` — `finalize_independent_review`
   archives the 5 REVIEW_FILES + landed_artifact at finalize time, so a
   checkout reset/clean can never again destroy finalized evidence.
3. `scripts/board/runner-agent.py` — `_staged_lane_defer()` hooked into
   `executor_defer_reason`: executor=opencode cards whose staged envelope
   targets this host are probed via `lane_gate.admit()`; transient
   lane-capacity denies (`wrong_stage`, `quota_exceeded`, `kill_switch`)
   defer with a board note and **no attempt burned**. Contract denials
   still fail loudly; `executor=devin` pins untouched.
4. Tests: archive-fallback survival test in `test_opencode_profiles.py`;
   5 defer tests in `test_executor_contract.py`. **286 tests pass.**
5. Trail: `docs/ssot/jobs/devnest/2026-12-08-opencode-lane-s2-promotion-stall.yml`.

## Why not "stage envelopes at current_stage" (task d alternative)

Rejected: at S2 the staged window still can't admit — S2 requires
`verifier.type=independent_devin` (ops-readonly profile is `held_out_py`
→ `weak_verifier`) and quota is already 5/5 spent. S3 is the first stage
the window can serve, so deferring until promotion is the correct fix.

## (c) Review result — documented hold + Tony decision raised

Fresh `lane_gate.py review` on idc02: **HOLD — "independent review
invalid: FileNotFoundError"** (pre-fix code; even post-fix this epoch has
no archive). Board request raised with options:
- **A ★** demote S2→S0 → requalify → re-climb with 5 fresh
  independently-reviewed jobs (clean audit trail; evidence now durable).
- **B** `promote --from-review` override honoring the committed
  2026-11-27 promote decision (needs small code change + sign-off).
- **C** hold at S2 — staged cards now defer quietly until decided.

The three burned cards were already re-pinned `executor=devin` by an
earlier session (19:32–19:33), so no cards are currently stuck.

## How to verify

- `python3 -m pytest tests/devnest/test_opencode_profiles.py
  tests/devnest/test_lane_gate.py tests/board/test_executor_contract.py`
- On idc02: `git -C ~/CascadeProjects/chaba rev-list --count
  HEAD..origin/master` → 0; `python3 scripts/devnest/lane_gate.py
  review` → hold until a fresh qualification epoch.
- After merge+sync, new finalized reviews leave
  `~/.local/state/opencode-lane/evidence/<review_id>/` behind.

lessons:
- lane review evidence under evals/opencode-lane/runs/ is untracked —
  any checkout reset/clean permanently destroys promotion evidence;
  finalize must archive into the state dir (now fixed).
- `lane_gate.py promote` re-runs review() — a promote decision that is
  never executed can become un-executable later when evidence is lost;
  render-and-execute should be one step.
- queue-staged lane envelopes pin the *target* stage (S3), not the
  lane's current stage — claims during the promotion gap must defer,
  not burn retries (now fixed in executor_defer_reason).
- git-safe-pull.sh repaired a 131-commit-behind exec checkout with only
  untracked residue cleanly — it is the right first tool for "dirty
  checkout" repairs before assuming manual reset is needed.
