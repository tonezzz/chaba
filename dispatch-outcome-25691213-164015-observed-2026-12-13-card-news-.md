# dispatch-merge-reconcile — outcome

Card: `dispatch-merge-reconcile` — fix the dispatch merge pipeline so
pushed-but-unmerged session branches are detected and reconciled,
auto-merge retries by rebasing instead of re-running the full test
gate, and close-out keeps an explicit `merge_pending` marker until the
merge is confirmed.

## What was wrong (the OPS-2291 strand, observed 2026-12-13)

`news-sentiment-thai-coverage` finished exit=0 and pushed
`dispatch/20261213-131131-problem-verified-2026-12-13-in` to origin,
then auto-merge lost the non-fast-forward race on all 3 attempts —
each retry re-ran the ~70s pytest gate, so kanban-commit kept moving
master inside every window. The worktree+meta were GC'd, and
merge-sweep reported "no session/worktree found ... may be gone"
while the branch sat pushed-but-unmerged on origin. The card sat in
review and master lacked the feature.

## What changed

**`scripts/board/dispatch_repos.py`** — split `_merge_and_gate` into
`_merge_and_guard` (merge + shadow + pin contract, no pytest) and
`_merge_and_gate` (guard + `baseline_aware_test_gate`). close_out's
push-retry loop runs the full gate on attempt 1 only; retries
2..`AUTO_MERGE_PUSH_ATTEMPTS` (now 5, `KANBAN_MERGE_PUSH_ATTEMPTS`)
fetch + reset + `_merge_and_guard` and reuse the attempt-1 verdict
(`tests.merge_retry` records the attempt). The race window per retry
shrinks from gate-length (~70s on chaba) to seconds — the actual fix
for the deterministic non-FF losses.

**`scripts/board/merge-sweep.py`** — two detection layers:

- `resolve_repo` now returns `(name, repo, synth_probe)`. When the
  probe has no usable session evidence (no head, no worktree) — or no
  repo resolved at all — the session branch is looked up on origin via
  `branch_repo` (ls-remote across `_merge_candidates`; >1 hit holds for
  a human). A synthetic probe preserves whatever exit/journal evidence
  the probe did collect, so the verified gate still works. The old
  "no session ... may be gone" flag now only fires when the branch
  truly isn't on origin either.
- New `sweep_stranded_branches` pass after the per-card lane: fetches
  `origin dispatch/*`, lists heads not yet ancestor of
  `origin/<base>`, maps branch -> card by task-id suffix then comms
  mentions (`_branch_cards`), and feeds mapped branches through the
  extracted `_merge_head` lane — same verified gate, `merge_strict`,
  conflict request. Conservative: queued/starting/failed-unverified/
  verified/in-flight cards skipped, repo-pin mismatches skipped,
  unmapped orphan branches counted and left alone.

**`merge_pending` is now a durable marker** (was a one-shot phase-B
flag that got popped unconditionally):

- `kanban-dispatch.merge_pending_one` re-sets it on transient
  close-out outcomes (push race exhausted, fetch error, session refs
  gone); `_fail_or_requeue` pops it.
- `runner-agent.close_out_merge` returns a 3-tuple; the finish body
  carries `merge_pending: true` for automerge-off / dr-missing /
  transient outcomes.
- `board-api.do_finish` stamps it on ok finishes carrying the flag,
  pops it on any verified verdict and on the failure path; the
  requeue/retry/re-spawn verbs pop it alongside `verified`.
- merge-sweep clears it on the verified stamp, `fail_attempt`
  requeue, and `drain_verified`. `render-board.py` already read the
  flag as a "code merged" check — the marker now actually persists.

## Immediate scope: OPS-2291 landed

Branch head `671f03710b2` is an ancestor of `origin/master` — landed
via plumbing merge (merge-tree + commit-tree + push with non-FF
retry). Verified content: en+th dual Google News feeds, Thai finance
lexicons, jobs trail
`docs/ssot/jobs/lab/2026-12-13-news-sentiment-thai-coverage.yml`.
Trail doc for this work:
`docs/ssot/jobs/board/2026-12-13-dispatch-merge-reconcile.yml`.

## Verification

- `git merge-base --is-ancestor 671f03710b2 origin/master` → true
- `pytest tests/board/test_merge_sweep.py` → 61 passed (3 new:
  gone-session synth-probe landing, stranded-scan comms-mapped
  landing, unmapped-branch ignore)
- `pytest tests/board/test_dispatch_close_out.py` → 66 passed (2 new:
  gate-runs-once across push retries, merge_pending transient/noop)
- `pytest tests/board/test_stalled_claim_lifecycle.py` → 49 passed
  (3 new do_finish merge_pending tests)
- `pytest tests/board/test_worktree_gc.py
  tests/board/test_runner_job_lifecycle.py` → 38 passed
- `pytest tests/board/test_board_api_action_persistence.py
  test_runner_agent_reconcile.py test_dispatch_runner_resilience.py`
  → 33 passed
- Full `tests/board` suite: 1355 passed, 6 failed — 1 was mine
  (`test_runner_tooling_contract` pin hashes for the edited
  runner-agent.py + dispatch_repos.py; fixed by bumping
  `scripts/devin/runner-tooling.manifest.json` in the same commit,
  15/15 now green). The other 5 are pre-existing upstream failures
  unrelated to this diff: `test_fleet_host_parsing` (3 — con01's
  declared fleet types in `ssot.kanban.yml` gained `dispatch` after
  the test's expectations were written; identical SSOT+test on
  origin/master) and `test_host_status` (2 — live kk-mac probe data).
  Plus `test_control_pane_projection` needs the gitignored generated
  `stacks/web/public/apps/board2/index.html` (`render-board2.py`
  generates it; 8/8 pass once generated).

## How the pieces fit now

A dispatch that pushes its branch but can't land it leaves
`action.merge_pending: true` on the card — an honest "merge not
confirmed" the board renders. merge-sweep's per-card lane reaches it
through session identity (with the new origin-branch fallback when
the session is GC'd); the reconcile pass reaches it through the ref
itself when even that chain is broken. Either way the same verified
gate + `merge_strict` + conflict-request machinery applies, and the
flag clears only when the merge is proven on origin.

lessons:
- Re-running a ~70s pytest gate inside every push-retry is what made
  non-FF losses deterministic — gate once, retry the cheap merge
  rebuild; the race window is the gate's duration, not the push's.
- `git fetch origin <branch>` writes FETCH_HEAD but `git rev-parse
  FETCH_HEAD` can resolve to a different ref's tip in plumbing merges
  — capture the branch sha explicitly (`rev-parse origin/<branch>` or
  ls-remote) before commit-tree, or you push an empty merge.
- A "session gone" probe is not "work gone": when the runner pushed
  the branch, origin refs/heads/dispatch/<tid> IS the deliverable —
  synthesize the probe from it instead of flagging may-be-gone.
- merge_pending only works as a *persistent* action field — popping it
  unconditionally in phase B made transient merge failures invisible;
  every terminal transition (verified stamp, requeue, retry, finish
  failure) must clear it explicitly.
- Scanning origin dispatch/* refs directly (not just session identity)
  is the reconcile layer that catches every break in the
  task_id -> probe -> repo -> fetch chain; keep it conservative
  (in-scope cards only, repo-pin match, head-moved recheck) so it
  can't guess a landing.
