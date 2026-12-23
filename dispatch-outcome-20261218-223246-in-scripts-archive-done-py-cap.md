# Dispatch outcome — fixture-archive-guard-durable-flag

Card: `fixture-archive-guard-durable-flag` (OPS-2392)
Branch: `dispatch/20261218-223246-in-scripts-archive-done-py-cap` — 1 commit (`5778a15cbba`), not pushed.

## What changed

Durable never-archive marks replace the unanswered-request hack that let the
2026-12-14 cap sweep archive `ada-ocb-eval-fixture` (both guard requests are
answered — the live fixture was unprotected until this merges).

- `scripts/board/board-api.py` — new `_archive_exempt(card)`: true when the
  card carries tag `eval-fixture` OR top-level `archive_exempt: true`.
  `do_archive` raises `ValueError("card is archive-exempt …")` for exempt
  cards on BOTH the verified and `cap=True` paths. `do=retire` is
  deliberately unaffected (explicit, reasoned, reversible).
- `scripts/board/archive-done.py` — `scan()` marks each aged candidate
  `exempt`; `plan()` excludes exempt cards from the verified AND capped
  lists so dry-run matches the write door; docstring + candidate-count
  line updated.
- `docs/ssot/kanban/cards/ada-ocb-eval-fixture.yml` — added
  `archive_exempt: true` + `eval-fixture` tag (two independent marks for a
  fixture that has rotted 3x); brief/spec rewritten to the durable
  contract; `updated` bumped to 2026-12-18 22:35; comms line added.
- `docs/ssot/kanban/ssot.kanban.yml` — `card_schema.archive_exempt`
  documented; `column_sla.done` archive note updated.
- `tests/board/test_archive.py` — +4 tests (cap skips field, cap skips
  tag, verified pass also blocked, `plan()` excludes exempt on both
  passes).
- `docs/ssot/jobs/kanban/2026-12-18-archive-exempt-durable-flag.yml` —
  decision/verification trail.

## Verification

- `pytest tests/board/test_archive.py` — 23 passed.
- `archive-done.py --days 0 --cap 600` dry-run on the worktree board
  (984 cards, 384 candidates): `ada-ocb-eval-fixture` appears 0 times.
  Without the marks it IS a cap candidate (done, unverified, no open
  requests) — confirmed by evaluating `_exempt` on the un-marked card.
- `do_archive(cap=True)` and `do_archive(cap=False)` both reject the real
  fixture card with the archive-exempt error.
- Eval surface: `GET /card/ada-ocb-eval-fixture` on live board-api
  resolves (column=done) — the card never leaves `cards/`, so
  ada-ocb-eval's `find_card()` probes are untouched; the marks land on
  the live card at merge (worktree → master → idc03 repo-sync).
- Pre-existing unrelated failure in the wider suite:
  `tests/board/test_control_pane_projection.py` needs the gitignored
  generated `stacks/web/public/apps/board2/index.html`, absent in this
  worktree (388 other tests passed before `-x` stopped there).

## Notes for reviewer

- Scope call: the exempt check guards BOTH archive paths, not only cap —
  "never archive" is the durable contract and the verified sweep is the
  same door. `do=retire` still works; removing the mark re-enables
  archive.
- Timing: the live fixture's old `updated` (2026-12-15) would have made it
  cap-eligible ~2026-12-22 under the 7d floor; this change bumps `updated`
  AND adds permanent marks, so merge any time before then is safe — after
  that the marks are the only guard and they are permanent.

lessons:
- Card YAML edits in dispatch worktrees need CHABA_ALLOW_CARD_COMMIT=1 at commit time (pre-commit blocks cards/ writes outside the served checkout); the card-union merge driver accepts them on merge.
- tests/board/test_control_pane_projection.py fails in fresh worktrees because stacks/web/public/apps/board2/index.html is gitignored/generated — environmental, not a regression.
- The live board fixture was unprotected between 2026-12-15 (v2 request answered) and this merge — request-state exemptions have a live exposure window; durable marks should land promptly.
