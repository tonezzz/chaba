# Dispatch outcome — ops-mddb-cms-vector-search-latency-recall-20261222-spec-gap

## Summary

The uncovered spec item was "(possible unseen done-conditions — card
note truncated at capture)". Root-caused it to a **board-api bug**:
`POST /card` stores `note` as `note[:500]` silently
(`do_create`, scripts/board/board-api.py). The parent card's note is
exactly 500 chars ending mid-word ("...rescore/disk I/O ac"), already
truncated in its creation commit — and since the card has no `spec:`,
the dispatch prompt fell back to `title+note`, so any done-conditions
past char 500 were genuinely absent from the prompt. The original text
is **unrecoverable** (board-api doesn't log bodies; no MDDB/session
artifact carries it).

Fix shipped on this branch: a `note` >500 chars now keeps `note[:500]`
and folds the remainder into `spec` — full `title+\n+note` when spec is
absent (exactly what the fallback would have built), else appended
under a `[note overflow]` marker — bounded by the 12000-char spec cap,
plus a `note exceeded 500 chars` comms audit line. Selftest coverage
added; write-door KB documents the cap + fold. Also fixed a
pre-existing test-isolation bug in `test_ref_allocation.py`
(process-global `_ref_hi_mem`/`_ref_seed_hi` leaked across fresh
CARD_DIRs — was failing on master).

Blast radius: ~14 live cards carry 500-char-truncated notes, incl.
three filed the same minute on 2026-12-22 ~06:58 (this parent +
ops-mddb-cms-jobruns-prune-bbolt-compact-20261222 +
ada-memory-stale-draft-backlog-triage-20261222). Flagged the two
siblings via card comms. Parent card is already `done` (verified
closeout 07:28); both its visible asks — :11027 latency breakdown and
overample=10 recall — were covered by dispatch 065946, and the embed-
pool remediation by dispatch 071108 (MEM-2965).

## Changes (dispatch branch `dispatch/20261222-073504-remainder-of-ops-mddb-cms-vect`, commit 900b81a87d1)

- `scripts/board/board-api.py` — do_create note-overflow → spec fold +
  comms audit; selftest spawn-note1/2/3 cases
- `tests/board/test_ref_allocation.py` — reset `_ref_hi_mem`/
  `_ref_seed_hi` per test (pre-existing isolation failure)
- `docs/kb/board-api-write-door.md` — field-caps note documents the
  500-char note cap and the new fold
- `docs/ssot/jobs/kanban/2026-12-22-board-api-note-truncation-spec-fold.yml` — trail doc

## How to verify

```
python3 scripts/board/board-api.py --selftest          # selftest ok
python3 -m pytest tests/board/test_ref_allocation.py  # 3 passed
python3 -m pytest tests/board/test_board_api_mutations.py  # 37 passed
```

After merge + idc03 repo-sync + board-api restart, `POST /card` with a
>500-char `note` yields `note`[:500] + `spec` carrying the tail + a
comms audit line. Full tests/board run: 1619 passed; remaining
failures are environmental and unrelated (control_pane needs
gitignored generated files absent from worktrees; ~15 runner_agent
tests fail on the live fleet devin rate-limit hold active at run time).

spec_coverage:
  - item: "(possible unseen done-conditions — card note truncated at capture)"
    status: done
    note: "unrecoverable by investigation (creation commit 7e76287907f already truncated; board-api logs no bodies; no MDDB artifact) — root-caused to board-api note[:500] silent cut and fixed via spec-fold + audit comms (commit 900b81a87d1); all recoverable asks verified covered (parent card done; MEM-2965 remediation merged); ~14 truncated live cards blast-radius documented, 2 in-flight siblings flagged via comms"

lessons:
  - "board-api POST /card caps note at 500 chars SILENTLY (note[:500]) while spec allows 12000 — note is also the title+note dispatch fallback for spec-less cards, so long Context/Done-conditions notes lose their spec tail at create; check `len(note)==500` + mid-word ending as the truncation signature"
  - "spec-gap remainder cards for '(possible unseen X — truncated at capture)' items are unclosable phantoms — declare done-with-note once the loss mechanism is root-caused/fixed, or the sweep re-cards the identical remainder forever"
  - "board-api writes are the only durable card path but request bodies aren't logged — when a card field arrives truncated, the pre-truncation text is usually unrecoverable; fix the door, don't chase the text"
  - "board-api module-level caches (_ref_hi_mem/_ref_seed_hi) are process-global — pytest files that redirect CARD_DIR per-test must reset them in setUp or high-water state leaks across tests"
  - "one session filing multiple cards in a minute multiplies a single write-door bug — the 2026-12-22 06:58 batch lost done-conditions on 3 cards at once; scan cards/*.yml for len(note)>=495 to size truncation blast radius"
