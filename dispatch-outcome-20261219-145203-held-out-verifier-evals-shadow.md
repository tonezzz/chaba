# Dispatch outcome — ops-storage-dryrun-scan-root-ambiguity

## Summary

The core bug was already fixed upstream before this dispatch ran: commit
`f58912010ed` ("ops: shadow fixture verifiers — accept main-checkout root
resolution", merged earlier 2026-12-19) made
`evals/shadow/fixtures/storage-dryrun/verify.py` derive the main checkout via
`git rev-parse --git-common-dir` and accept stale candidates that exist under
EITHER the shadow worktree or the originating checkout — so a run that scans
the real repo still verifies. What remained undone per the card's done-when
was "add a fixture self-test that runs verify.py against a synthetic
artifact" — nothing exercised the dual-root path, which is why the epoch-14
haiku failure was found by a live run rather than a test.

## What changed

`evals/shadow/fixtures/storage-dryrun/verify.py` (+81 lines, commit
`6a302ccde78` on `dispatch/20261219-145203-held-out-verifier-evals-shadow`):

- New `--self-test` CLI flag. Builds a synthetic environment in a tempdir:
  `git init` main repo + one commit + `git worktree add --detach` linked
  worktree, stages `evals/shadow/task/{inputs,artifacts}` inside the
  worktree, places a `*.pyc` candidate ONLY under the main checkout (the
  git-root escape), and runs `verify()` three ways:
  1. main-checkout-only candidate → verdict pass (the fixed behavior),
  2. candidate that exists nowhere → dry-run check fails,
  3. sanity: the two roots are genuinely distinct and `_main_checkout`
     resolves the worktree back to the main checkout.
- Exits 0 on pass, 1 on fail; prints a JSON report like the normal path.

## Result / verification

```
$ python3 evals/shadow/fixtures/storage-dryrun/verify.py --self-test
{
 "self_test": "pass",
 "checks": {
  "main-checkout candidate verifies": true,
  "missing candidate fails": true,
  "worktree != main checkout": true
 }
}
```

Normal invocation unchanged: `verify.py <task_dir>` still prints the same
verdict JSON; running it against this worktree correctly reports
`artifact readable: false` (no staged artifact here, as expected).

Options (a) stage absolute paths and (c) name the worktree in the prompt
were deliberately not taken: option (b) — verifier tolerance — is already
merged, is the least invasive, and keeps the fixture honest (an agent that
scans the wrong tree still gets graded on truthful output). The self-test
now locks that behavior in.

## Deliverables

- Commit `6a302ccde78` — `evals/shadow/fixtures/storage-dryrun/verify.py`
- Card comms posted with outcome + repro command.

lessons:
- Check card comms before re-implementing: the verifier half of this card
  was already merged (f58912010ed) 50 min before this dispatch queued —
  only the self-test remained. The card was re-queued by wave 59 without
  noting the partial fix.
- `git worktree add --detach` needs an existing commit; `git init` +
  `commit --allow-empty` with `-c user.email/-c user.name` is the
  dependency-free way to synthesize a main+linked-worktree pair in a
  self-test.
- Fixture verifiers are held-out (sparse-excluded from arm worktrees), so
  a `--self-test` flag inside verify.py itself is the right place — there
  is no shared fixture-test registry to wire into.
