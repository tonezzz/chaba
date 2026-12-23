# dispatch-outcome — merge-sweep commit queue (merge-sweep-writes-uncommitted-autostash-eats)

## What changed

`scripts/board/merge-sweep.py` — every `locked_edit` card mutation (verified
stamp, `drain_verified` column move, `fail_attempt` requeue, sweep stamps,
comms/request fallbacks, stalled-claim reaper moves) is now committed
immediately after the atomic YAML write, **while the `/tmp/board-api.lock`
flock is still held**:

- `_commit_card_file(p, cid)` resolves the checkout containing `CARD_DIR`
  via `git rev-parse --show-toplevel` (cached per `CARD_DIR`), skips when
  it isn't a worktree or the checkout's `<gitdir>/chaba-role` is
  `exec`/`readonly` (the `--no-verify` commit would bypass the pre-commit
  role guard), then runs `git add` + pathspec-scoped
  `git commit --no-verify -qm "merge-sweep: <cid>" -- <relpath>` with a
  porcelain clean-check and 3 bounded retries (0.4s) for index.lock /
  mid-rebase contention.
- Committing inside the same flock `git-safe-pull`'s pull phase needs makes
  write+commit atomic against the autostash — strictly stronger than
  board-api's own post-release commit worker (whose residual window the
  OPS-2066 outbox covers). A failed commit just leaves the file dirty —
  kanban-commit remains the backstop, never worse than before.
- `MERGE_SWEEP_COMMIT=0` opts out (mirrors `BOARD_API_COMMIT=0`);
  `MERGE_SWEEP_COMMIT_RETRY_S` / `MERGE_SWEEP_COMMIT_TRIES` tune retries.
- Module docstring updated (single-writer safety + env list).

`tests/board/test_merge_sweep.py` — `_git_cards_repo()` makes the fixture
cards dir a real git checkout; `test_locked_edit_write_lands_commit` drives
a verified card through `sweep_card -> drain_verified` and asserts a
`merge-sweep: test-card` commit exists, the card file is porcelain-clean,
and HEAD's blob carries `column: done`. `test_locked_edit_commit_disabled_by_env`
asserts the env opt-out preserves the old dirty-until-sweep behavior.

`docs/ssot/jobs/board/2026-12-08-merge-sweep-commit-queue.yml` — job trail.

## Why direct commit, not board-api /action

`/action` verbs (queue/retry/close/hold) cannot express verified stamps,
`auto_close` records, or `fail_attempt` requeue semantics — and merge-sweep
already runs on the writer checkout (`chaba-tony-dell` on idc03), so the
served tree IS the commit target. Direct commit also covers the
locked-YAML fallback writes (comms/requests when board-api is down).

## Verification

- `python3 -m unittest tests.board.test_merge_sweep` — 58 passed
  (56 baseline + 2 new).
- `python3 -m unittest tests.board.test_worktree_gc
  tests.board.test_stalled_claim_lifecycle tests.board.test_card_io_atomic`
  — 70 passed.
- The spec's live check ("stamp a test card verified via sweep_card,
  confirm a commit within ~60s") is covered by
  `test_locked_edit_write_lands_commit`: the commit is synchronous inside
  `locked_edit`, so it exists the moment the write returns — orders of
  magnitude inside 60s, no kanban-commit wait. Live confirmation happens on
  idc03's next merge-sweep tick after this branch lands (the unit runs
  `~/CascadeProjects/chaba-tony-dell/scripts/board/merge-sweep.py`, which
  repo-sync updates).

## Notes for the reviewer

- Commits are local; kanban-commit.timer still owns push (unchanged model —
  same as board-api writes).
- Per-write commits add ~3 git subprocesses (~100-300ms) per locked_edit;
  a heavy sweep pass stays far inside the 15-min cadence, and each flock
  hold stays well under board-api's 5s slow-log threshold.
- `checkout_role()` is referenced by `_commit_ctx` before its definition
  in the file — resolved at call time, module fully loaded; no issue.

lessons:
- merge-sweep is a batch script — board-api's threaded commit worker doesn't port; committing synchronously inside the already-held board flock is both simpler and atomic vs git-safe-pull's autostash phase.
- `git commit -- <pathspec>` is the right scope primitive: it commits only the named file's worktree state and leaves other producers' staged/dirty files alone — same pattern board-api's _commit_paths uses.
- Tests that patch ms.CARD_DIR to plain tmpdirs are unaffected by the commit path (rev-parse fails -> skip); a git-backed fixture is needed to exercise it.
