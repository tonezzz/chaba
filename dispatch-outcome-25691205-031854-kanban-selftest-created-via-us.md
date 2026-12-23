# Dispatch outcome — kanban-selftest-71c594 (attempt 8, tony-dell)

## Self-test verdict: PASS

Live loop evidence verified this run:

- Card re-queued 2026-12-05 03:17 (tony + ada queue-request), classified
  devin (fallback), claimed by tony-dell 03:18, unit
  `devin-task-25691205-031854-kanban-selftest-created-via-us` started.
- `/queue` heartbeat on idc03 shows tony-dell `active` entry for this
  card/unit, age ~20s at check time — producer proof.
- Comms round-trip confirmed: progress + this outcome posted via
  board-api `/comment` — consumer proof.
- Card carries no `spec:` block (known pitfall) — verified by evidence,
  not literal spec.

## Prior-run failure investigated + fixed

The reported prior failure was the 2026-12-04 21:07 close-out tail on
run 7 (idc02): merge-sweep merged `83814a71` and GC'd the session
worktree+branch at 20:59, then the runner-side `close_out` ran at 21:07
and emitted three error notes on already-landed work:

1. `branch push failed: cannot change to <worktree>` — `session()` had
   captured the worktree path while lesson banking (~1194 MDDB posts)
   ran for minutes; merge-sweep GC'd the tree mid-close-out.
2. `push failed AND patch-relay failed: cannot pin session head` —
   bundle export against the gone worktree.
3. `auto-merge not done: push rejected (fetch first)` — `merge_state`
   judged ancestry on the runner's STALE `origin/master`; the merge step
   re-fetched (head now inside), re-merged as already-up-to-date, ran
   the ~70s test gate, then lost the non-FF push race — twice.

### Fix (dispatch branch `4602b8e87c1`)

`scripts/board/dispatch_repos.py` `close_out()` now fetches
`origin/<base>` and checks for an already-landed head BEFORE the
push/relay/merge steps; landed heads return `merged+noop` (or the
empty-session noop on first-parent) with no branch push — nothing to
strand when the work is already on origin. The post-push `merge_state`
re-check remains the authoritative gate. Shared verdict factored into
`_landed_result()`; `runner-tooling.manifest.json` pin bumped.

Regression test `test_already_landed_on_stale_base_returns_before_push`
reproduces the incident: a third clone lands the head while the runner
checkout's `origin/master` stays stale; close_out must return
merged+noop without pushing.

### Verify

- `python3 -m pytest tests/board/test_dispatch_close_out.py -x -q` → 54 passed
- Full merge-gate smoke set → 411 passed

## Notes

- The card's repeated re-queue churn (attempt-cap refusals on
  2026-12-03/04, then Tony `do=retry` 20:25) is the self-test exercising
  the retry rails — runs 5/6/7 each landed real fixes (result_is_failure
  gate, build_task_text gate, answer-sweep apply_verb parity).
- Side-find from run 7 already carded as ADA-1756; nothing new to card
  this run.

lessons:
- close_out's ancestry judgment must freshen origin/<base> first — merge-sweep lands heads mid-close-out and a stale remote-tracking ref turns already-merged work into a doomed re-merge + lost push race.
- bank_outcome_lessons can run for minutes (1000+ MDDB posts) — anything captured before it (worktree path, base ref) can be stale by the time push/merge runs.
- runner-tooling.manifest.json pins dispatch_repos.py by sha256 — any edit to it MUST bump the pin in the same commit or test_runner_tooling_contract fails the merge gate.
- Self-test cards with no spec: verify the loop by live evidence (/queue heartbeat, comms round-trip, action state) and fix whatever real bug the run surfaces — that IS the test.
