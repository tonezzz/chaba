# dispatch outcome — merge-sweep-repo-field-unknown-no-land

## What was wrong

merge-sweep resolved the landing repo as `meta.repo or action.repo or ""`.
`action.repo` was never written back to the card — kanban-dispatch's
`start_pending` defaults it to `chaba` for the session build but leaves
the card field empty. A card with no `action.repo` AND a probe that
couldn't supply `meta.repo` (dead runner, pruned meta) resolved to `''`,
`served_repo("")` found nothing, and every pass logged
"no served checkout for repo '?'" ('?' = empty-name display fallback).
The pushed dispatch branch sat unmerged until a human landed it.

## What changed

`scripts/board/merge-sweep.py`
- Probes now emit `repo_name`: remote probe maps repo_root back through
  the builtin repo table + `$DISPATCH_DIR/repos.conf` (incl. the
  pruned-worktree branch-in-clone path via `hit_name`); local
  `session_probe` does the same via `dr.repos()` realpaths.
- `served_repo` canonicalizes names via `dr.canon_repo`.
- New `resolve_repo(card, probe, tid, dry)`: precedence
  session meta.repo -> probe.repo_name -> action.repo -> the
  `dispatch/<tid>` branch on origin (`branch_repo` ls-remotes
  `refs/heads/<branch>` across SERVED + repos-table candidates; 0 or
  >1 hits holds for a human). Repairs `action.repo` on the card
  (`locked_edit(touch=False)` + one comms line) whenever the resolved
  name differs. When the probe has no usable session evidence but the
  branch is on origin it returns a synthetic probe (ls-remote sha,
  preserved exit/unit/journal evidence) so inbox_relay gets first shot
  and the normal verify gate still runs.
- `sweep_card` uses `resolve_repo`; on empty/dead probes it tries
  inbox_relay then the synthetic probe before flagging session_gone.

`scripts/board/board-api.py` — `do_claim` stamps
`action.repo = "chaba"` for dispatch-type actions with no repo,
atomically with the claim.

`scripts/board/kanban-dispatch.py` — `mark_start` stamps the same
default; `start_pending` hardened to `str(a.get("repo") or "chaba")`.

Tests: `tests/board/test_merge_sweep.py` repo-resolution section
(repo-less card lands via probe repo_name + repairs action.repo;
unreachable runner lands via origin branch; two-repo ambiguity holds
with `sweep.no_repo`); `tests/board/test_stalled_claim_lifecycle.py`
claim-stamp tests.

Job doc: `docs/ssot/jobs/kanban/2026-12-05-merge-sweep-repo-resolution.yml`

## Result / how to verify

- `python3 -m pytest tests/board/test_merge_sweep.py` — 48 passed
- `python3 -m pytest tests/board/test_stalled_claim_lifecycle.py` — 46 passed
- `python3 -m pytest tests/board/test_board_api_mutations.py
  tests/board/test_board_api_action_persistence.py
  tests/board/test_kanban_dispatch_rails.py
  tests/board/test_dispatch_close_out.py
  tests/board/test_claim_order.py` — 112 passed
- Commits on `dispatch/25691205-155208-merge-sweep-cannot-land-dispat`
  (incl. the compaction commit carrying the bulk of the diff + a
  follow-up fixing a label/value swap in `resolve_repo`'s precedence
  loop that the new e2e test caught: name resolved to the literal
  string 'meta.repo').

lessons:
- unittest/pytest method order is alphabetical — a failing test can be
  preceded by an unrelated pass; reproduce the single test before
  assuming ordering/pollution.
- When a precedence loop iterates (label, value) pairs, unpack them in
  that order — swapping produces a name that is literally the label
  string and fails only on the "found" path.
- merge-sweep's '?' in "no served checkout for repo '?'" is a display
  fallback for an empty repo name, not a stored value — check
  action.repo/meta.repo emptiness first.
