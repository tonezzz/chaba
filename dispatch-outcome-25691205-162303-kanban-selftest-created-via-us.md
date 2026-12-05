# Dispatch outcome — kanban-selftest-71c594 (run 10, tony-dell)

## Self-test loop evidence (all verified live)

- Re-queue 16:17 (tony+ada "queued for processing") → classify devin
  (fallback conf 0.15) → host defers: tony-dell local cap 3/3, mn01 cap
  1/1, con01 load 1.13 → **tony-dell claimed 16:22** → unit
  `devin-task-25691205-162303-kanban-selftest-created-via-us` active
  since 16:23:09 → `/queue` heartbeat fresh (tony-dell age ~57s, this
  unit listed active) → card comms round-trip ok (progress comments
  posted and visible).
- Prior run 9's fix (7892d9c9b7d, verified-card re-queue attempt
  budget) confirmed landed: ancestor of origin/master, merge
  348f4104244. Run 8's close_out freshen (4602b8e87c1) also in master.

## Fix on this branch — close_out GC'd-refs landed verdict

Run 9's close-out reported `auto-merge not done: no session repo … close
will block until merged` at 14:09 — but merge-sweep had already landed
its branch (merge 348f4104244 @ 14:05) and collected worktree+branch.
session() resolved no repo_root, so close_out skipped before ever
checking whether the work was on origin.

`scripts/board/dispatch_repos.py`:

- New `_gc_landed_verdict(s)` — when repo_root is unresolvable, fetch
  `origin/<default>` in the declared repo (meta.repo → repos.conf) and
  check durable evidence that survives ref GC: `dispatch-outcome-<tid>.md`
  on base, or a base commit whose message contains the session branch
  name (`--grep=<branch>`, never the bare tid — a short tid substring-
  matches unrelated history; caught by test_missing_session_is_silent_noop).
- Verdicts: `merged` → merged+noop (same semantics as _landed_result —
  verified stamp still gated on unit exit evidence downstream);
  `unlanded` (exit_code==0 but no evidence) → explicit "work may be
  unmerged" skip; `unknown` (no exit_code / no fetchable base) → the
  old benign "no session repo" skip.
- `scripts/devin/runner-tooling.manifest.json` pin bumped for
  dispatch_repos (tooling contract).

Tests: 4 new cases in `tests/board/test_dispatch_close_out.py`
(merged-via-doc, merged-via-grep-no-doc, unlanded-clean-exit warns,
missing-exit_code benign). Full chaba smoke gate: **432 passed**.

Job doc: `docs/ssot/jobs/kanban/2026-12-05-closeout-gc-landed-verdict.yml`.

## How to verify

- `python3 -m pytest tests/board/test_dispatch_close_out.py -x -q`
- Card comms show this session's progress + final entry; merge-sweep
  will land `dispatch/25691205-162303-kanban-selftest-created-via-us`.

lessons:
- Bare-tid `git log --grep` substring-matches unrelated history — grep the full `dispatch/<tid>` branch name; test_missing_session_is_silent_noop caught it against real chaba origin/master.
- dispatch_repos.py is tooling-pinned: any edit needs a sha256 bump in scripts/devin/runner-tooling.manifest.json in the same commit or test_runner_tooling_contract goes red.
- merge-sweep can land+GC a session's worktree+branch BEFORE close_out runs — session() resolving no repo_root does NOT mean unmerged; check origin/<base> for the outcome doc / branch-named merge commit.
- exit_code==0 in the task dir is the clean-exit signal that separates "work lost" from "unit killed" when refs are gone.
