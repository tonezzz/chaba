# Dispatch outcome — ops-merge-gate-gitignored-artifact

## What changed

`scripts/board/merge-sweep.py` — the verified gate now recognizes
`executor=opencode:profile-run` lanes whose deliverable is a
gitignored artifact rather than a commit delta:

- `REMOTE_SESSION_PROBE` and `_local_exit_evidence` collect
  `profile_verified` (parsed `profile-verified.json`) and
  `artifact_out` (taskdir `artifact.out` exists) — both local and
  ssh-remote runner probes.
- New `profile_run_gate(probe, card)` returns:
  - `verified` — meta.executor is `opencode:profile-run` AND
    profile-verified.json carries an `artifact_sha256` for THIS card
    AND usage.json shows `artifact_landed=true` + verifier pass
    (`verdict=pass` or `verifier_pass`) AND `artifact.out` exists.
  - `pending` — executor matches but closeout evidence incomplete.
  - `none` — every other executor (zero behavior change).
- `verify_gate`: `verified` substitutes the artifact proof for gate
  (b) regardless of commit delta; `pending` + empty diff returns
  **hold** (verify_hold flag) instead of the zero-commit fail —
  `finish_profile_dispatch` owns the pass/fail verdict and posts
  `verified=False` itself on real failure, so the sweep never
  double-fails or auto-retries a paid run.
- `gc_runner_worktree` skips profile-run sessions (pending or
  verified): the gitignored run dir is the deliverable's evidence;
  `dispatch-wt-sweep`'s forensic window remains the reaper.
- Gate header comment documents the exception.

`tests/board/test_merge_sweep.py` — 5 new cases: verified artifact
closes to done with zero commits; pending closeout holds without
requeue or zero_commit stamp; mismatched-card and unlanded-artifact
evidence hold; worktree-GC guard. Full file: **94 passed**.

`docs/ssot/jobs/board/2026-12-22-merge-gate-gitignored-artifact.yml` —
job trail doc.

## Result

Commit `5c22dd720c6` on `dispatch/20261222-204205-2026-12-15-ops-2558-paid-canar`
(3 files, +263/-1). Not pushed, per dispatch rails — merge-sweep
lands it. A verified profile-run card now stamps `verified` and
auto-closes via the normal drain without needing a merge; the
nothing-committed retry loop is closed for this lane.

## How to verify

- `python3 -m pytest tests/board/test_merge_sweep.py -x -q` → 94 passed.
- After merge: next `executor=opencode:profile-run` dispatch whose
  closeout writes `profile-verified.json` + `artifact.out` +
  `artifact_landed`/`verdict` in usage.json will show comms
  "profile-run artifact verified (sha256=…)" and close to done
  instead of "verified gate failed — no delivered work".

spec_coverage:
  - item: "merge gate recognizes gitignored-artifact lanes: executor=opencode:profile-run + artifact_landed=true + verifier pass + profile-verified.json present -> verified=true regardless of commit delta"
    status: done
    note: "profile_run_gate() + verify_gate substitution; test_profile_run_verified_artifact_closes_without_merge"
  - item: "the artifact IS the deliverable (worktree + taskdir/artifact.out)"
    status: done
    note: "probe collects artifact_out + profile_verified; gc_runner_worktree skips profile-run sessions so run-dir evidence survives"
  - item: "Done: a verified profile-run card closes to review/done without needing a merge; no retry loop"
    status: done
    note: "verified stamp -> drain_verified auto-close; pending evidence holds (verify_hold) instead of fail_attempt requeue — no retry burn"

lessons:
  - merge-sweep's verified gate has TWO probe implementations that must stay in sync: REMOTE_SESSION_PROBE (ssh) and _local_exit_evidence (host==HOST) — new taskdir evidence fields belong in both.
  - runner-agent's finish_profile_dispatch is the authoritative verdict for profile-run cards; merge-sweep should hold on pending closeout evidence, never fail on commit delta — a bare exit code must not auto-retry a paid run.
  - gc_runner_worktree's clean-status check ignores gitignored files, so it would happily reap a worktree whose entire deliverable is gitignored — artifact lanes need an explicit GC exemption.
