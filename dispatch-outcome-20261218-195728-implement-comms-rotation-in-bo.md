# Dispatch outcome — comms rotation in board-api (card-comms-rotation-standing-cards / KNB-0083)

## What changed

Chose archive sink **(a)**: per-card append-log at `docs/ssot/kanban/card-archive/<id>.yml`,
bound to the existing `card-union` merge driver so concurrent appends union-merge instead of
conflicting. Rejected MDDB (service dependency in the write path, not greppable in-repo) and
monthly rotation (append-log + union driver already covers the conflict case).

- `scripts/board/board-api.py` — `comms_add` now rotates after every append:
  - `comms` capped at `BOARD_API_COMMS_CAP` (default 200); oldest overflow moves to the archive.
  - `requests` capped at `BOARD_API_REQUESTS_CAP` (default 200) but **only resolved entries**
    (`status: answered|closed`) rotate — open asks always stay live on the card.
  - Archive write happens BEFORE the live list truncates; a failed archive write leaves the
    card untouched, so entries are relocated, never dropped. Live list is mutated in place
    (`entries[:] = kept`) so callers holding the list reference stay correct.
  - Every requests mutation is accompanied by a `comms_add`, so the single hook covers both
    histories. Archive files queue for the existing post-lock commit worker via `_queue_commit`.
- `.gitattributes`, `scripts/git-safe-pull.sh`, `scripts/install-hooks.sh` —
  `docs/ssot/kanban/card-archive/*.yml merge=card-union`, self-armed into `info/attributes`
  alongside the `cards/*.yml` line. Archive files mirror card shape (`{id, kind:
  card-history-archive, comms, requests}`) so `merge_cards` unions comms (dedup on
  at|from|text) and requests (by id).
- `scripts/ssot-validate-all.mjs` — `kanban/card-archive/` added to the kanban bloat
  exemption (same class as `kanban/cards/`: board-mutated append-only data).
- `tests/board/test_board_api_history_rotate.py` — 4 new tests.
- `docs/ssot/jobs/kanban/2026-12-18-comms-rotation.yml` — decision/runbook trail.
- `reports/SSOT_OPTIMIZATION_{WARNINGS,SUGGESTIONS,METRICS}` — baseline refreshed by the
  sanctioned full `ssot-optimize.mjs` run (also absorbed one unrelated already-committed
  idea-register warning that postdated the baseline).

## Migration

34 existing oversized cards rotated in this branch — e.g. job-auto-health-idc03 1017→200
comms (817 archived), runner-tool-drift-fleet 1444→200, timer-alert-tony-omen-log-shipper
1225→200. Verified counts: card keeps newest CAP, archive holds the remainder, sums match
originals. `card-archive/` is a sibling of `cards/` (not under it), so every consumer that
globs `cards/*.yml` (load_cards, render-board2, kanban-stats, lesson_qc, report-ledger,
board-janitor) never sees archives as phantom cards. `/card` GET and board render keep
showing the newest CAP comms; archive is plain greppable YAML.

## Verification

- `python3 -m unittest tests.board.test_board_api_history_rotate` — 4/4 pass
  (250 comms → card=200 + archive=50; cross-call append; resolved-only request rotation
  with open-request survival; under-cap no-op).
- Regression: test_board_api_reads, test_board_api_mutations,
  test_board_api_action_persistence, test_board_api_claim_gates,
  test_card_date_serialization — 113 tests, all OK. merge-card-yaml --selftest OK.
- Commit `da060d48d6c` on `dispatch/20261218-195728-implement-comms-rotation-in-bo`.

## Notes for review

- Rotation activates when idc03's served checkout pulls this merge; until then live
  board-api keeps appending unbounded and trims back to CAP on the first write after deploy.
- Archive files grow unboundedly by design (audit trail); revisit with monthly sharding only
  if a single card's archive rewrite cost becomes measurable.

lessons:
- ssot-optimize-gate's baseline resolves from the STAGED warnings blob — after adding large
  kanban-adjacent YAML, exempt the path class in ssot-validate-all.mjs and run the FULL
  `node scripts/ssot-optimize.mjs` (not --staged) before committing, or the gate fails on
  bloat warnings for files that are board-mutated data, not debt.
- comms_add is the single funnel for both comms and requests mutations (every request
  raise/answer/close is accompanied by a comms_add) — one hook covers both histories.
- Mutating card["comms"] in place (entries[:] = kept) matters: callers may hold the list
  reference across comms_add calls.
