# dispatch outcome — ops-priority-door-and-dedupe (attempt 2)

## What this run did

Attempt 1 (con01, 2026-12-19) implemented both fixes on
`dispatch/20261219-212746-tony-approved-chat-2026-12-19-`
(ca0ae412168 + 42a63f85420) but merge-sweep could not land it: conflicts
in `scripts/board/board-api.py`, `scripts/board/board-cli.py`, and
`docs/ssot/kanban/.render-state-board2` against a master that had moved
~1400 commits (master added `auto_done_when`/`autonomy`/`ref` card-set
fields and board-cli `--ref` in the same regions). Tony answered all
three merge-conflict requests: "resolve — let devin resolve the conflict
and land it".

This run merged the old dispatch branch into fresh `origin/master` on
`dispatch/20261220-073842-tony-approved-chat-2026-12-19-` and resolved
the conflicts as unions:

- **board-api.py** — `priority` joined `meta_keys` in `do_card_set`
  (admitted on any card, skips the dispatch-action gate, validated vs
  `PRIORITIES`, `''` clears, audited `by <from>: <reason>` in comms)
  alongside master's `auto_done_when`/`autonomy`/`ref`; endpoint +
  function docstrings unioned; selftest asserts for both feature sets
  coexist. The FIX-2 dedupe block (~250 lines: `_dedupe_*` helpers,
  `_coverage_overlap_notes`, `EVENT_TAXONOMY_FILE`) and its `do_create`
  hook auto-merged cleanly.
- **board-cli.py** — kept master's `--ref` and the branch's `--priority`
  (plus the `queue`/`retry` action verbs from the card's scope-addition
  comm); usage line now lists both.
- **.render-state-board2** — took master's hash (generated state,
  regenerates).
- **docs/kb/board-api-write-door.md** — auto-merged branch version;
  extended the `/card-set` contract rows to also name master's
  `auto_done_when`/`autonomy`/`ref` fields so the doc matches the
  merged whitelist.

Merge commit `837f5c7a25f` pushed to origin — the branch now contains
master, so merge-sweep's merge into master is trivial.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`
  (includes the priority-door asserts and the fake-taxonomy-row dedupe
  asserts).
- Merge-gate pytest set (REPO_TESTS['chaba'], the exact files
  merge-sweep runs): **287 passed** — including
  `test_claim_cycle_races.py` which flaked/fail-held attempt 1.
- Targeted: `test_board_api_mutations.py`, `test_board_cli.py`,
  `test_card_set_ref.py`, `test_board_api_main.py` → 66 passed.
- Pre-commit hooks on the merge commit: SSOT validation +
  ssot-optimize gate clean.
- `git diff origin/master...HEAD` = 5 files, +678/−44 — exactly the
  intended change set, no card-YAML edits, no stray files.

## spec_coverage

- item: "FIX 1 — admit 'priority' in do_card_set whitelist with
  validation vs priority vocabulary, 'changed' comms, selftest asserts"
  status: done
  note: board-api.py meta_keys += priority; PRIORITIES
  high|medium|low, case-normalized, '' clears; selftest block at ~11576;
  verified by --selftest + test_board_api_mutations.
- item: "FIX 2 — coverage-aware dedupe: advisory 'possible
  duplicate/overlap' comms at /card create matching taxonomy rows +
  live-card rare-token overlap; never blocks; selftest with fake
  taxonomy row"
  status: done
  note: _coverage_overlap_notes + helpers merged intact; do_create hook
  appends chaba comms; selftest fake-row block at ~11758 asserts both
  taxonomy and live-card hits plus a clean-card negative.
- item: "board-cli queue/retry verbs + --priority (card comms
  scope-addition 2026-12-19 20:30)"
  status: done
  note: action choices queue|retry and card-set --priority preserved
  through the merge; --ref unioned in.
- item: "docs/kb note if contract changes"
  status: done
  note: docs/kb/board-api-write-door.md documents the priority door,
  dedupe comms, and the full card-set field set.
- item: "existing tests still pass"
  status: done
  note: 287 merge-gate tests + 66 targeted tests green on the merged
  tree.
- item: "land the prior dispatch branch (Tony: 'resolve the conflict
  and land it')"
  status: partial
  note: conflicts resolved, verified, and pushed as
  dispatch/20261220-073842-...; actual merge to master is merge-sweep's
  gate — cannot be self-verified from the worktree.

## Lessons

- Merge-conflict dispatch reruns: merge the OLD dispatch branch into a
  fresh origin/master worktree branch (not re-implement) — preserves
  the prior commits and makes merge-sweep's final merge trivial.
- board-api.py /card-set grew two independent field families on
  master (routing: lane/executor/model/tags/paid_approved; card-level:
  spec_verified/auto_done_when/autonomy/ref) — future field doors belong
  in `meta_keys` when they must work on non-dispatch cards.
- `.render-state-board2` is a generated hash file — on merge conflicts
  take master's side; it regenerates.
- The merge-gate pytest set lives in `dispatch_repos.py REPO_TESTS` —
  replicate it locally with
  `uv run --quiet --no-project --with=pytest --with=pyyaml python -m pytest <files> -x -q`
  on hosts without a venv.
