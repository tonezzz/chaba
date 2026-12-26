# Dispatch outcome — kanban-ref-duplicate-burndown

Card: `kanban-ref-duplicate-burndown` (KNB-2753)
Branch: `dispatch/25691220-003132-context-verified-2026-12-19-sc`
Commits: `acfad98db4f` (door + lint rescope + docs + test), `b3a0c5140fd` (ref-dup-audit.py)

## What was found

- The card's "171 duplicate refs" figure was stale. Enumerating with the
  lint's exact scope (`kanban/cards/*.yml` + `kanban/card-archive/*.yml`,
  non-recursive, `kind: card-history-archive` skipped) on both this
  worktree and the idc03 served checkout found **20 dup groups, 5
  live-involved** — every one a live card sharing its ref with exactly
  one `done` card: OPS-0011, OPS-1716, OPS-1737, OPS-2222, OPS-2453.
- `kanban/cards/archive/` (2,473 snapshots) is NOT in the lint's
  ref_map scope; 94 live refs also collide with archive snapshots, but
  `card_path` resolves live-first and `/board/resolve` never sees the
  archive, so those are not ambiguous for `/card/<ref>` — left as-is,
  noted here for the record. `ref-dup-audit.py --archive` reports them.
- board-api had **no ref-edit door**: `/card-set` admitted only
  lane/executor/model/tags/paid_approved/spec_verified/auto_done_when/
  autonomy. `/card` create accepts explicit refs but only at create.

## What changed (this branch)

1. **`scripts/board/board-api.py`** — `/card-set` now admits
   `set:{ref: 'CAT-NNNN' | 'next'}` as card-level metadata (same class
   as `spec_verified`: any card, dispatch running or not). Explicit refs
   are validated `REF_RE`, checked unique across live cards AND
   `cards/archive/` via new `_ref_users()` text-scan, and reserved via
   `note_ref` (OPS-1037 rule). `'next'` draws from `alloc_ref` and keeps
   the card's current CAT- prefix. Every edit writes an audit comms
   line. `board-cli.py card-set` gained `--ref`.
2. **`scripts/ssot-validate-all.mjs`** — `ref_unique` rescoped: warns
   only when >=2 non-terminal cards (column != done, not under
   card-archive/) share a ref, or exactly one live card shares with
   terminal cards. Terminal×terminal dups are silent; warnings attach
   to the live card's result only. `config.lint.ref_unique` severities
   are warn|error only — no lower tier exists, so live+terminal warns
   at the same floor (documented in the code comment).
3. **`docs/ssot/kanban/ssot.kanban.yml`** — new `card_schema.ref` note
   documenting the contract; **`docs/ssot/ssot.programs.yml`** lint
   comment updated.
4. **`scripts/board/ref-dup-audit.py`** — read-only enumerator +
   classifier (`--json`, `--archive`).
5. **`tests/board/test_card_set_ref.py`** — 7 tests covering explicit/
   next/auto ref, prefix preservation, no-action cards, collision and
   malformed refusal, self no-op, no-clear. All pass; board-api
   `--selftest` ok.

## Live renumber (done on idc03 served checkout)

The running board-api predates the new door, so per the spec's fallback
the 5 live cards were renumbered via the served-checkout hand-fix path:
ssh idc03 → held `/tmp/board-api.lock` → `alloc_ref`/`ref_cat`/`load`/
`save`/`comms_add` from the served `board-api.py` → explicit
`git add`+`commit --no-verify` of exactly the touched paths (same shape
as `_commit_paths`). Result, committed as `93804b5abda` on idc03 master:

| card | old ref (stays on done twin) | new ref |
|---|---|---|
| lab-meshtastic-th | OPS-0011 | OPS-2785 |
| timer-alert-idc03-chaba-bge-education-shadow | OPS-1716 | OPS-2786 |
| ansible-repo-sync-recover-rollout | OPS-1737 | OPS-2787 |
| set50-factsheet-wayback-history | OPS-2222 | OPS-2788 |
| god-session-intraday-h0 | OPS-2453 | OPS-2789 |

`.ref-seq` = 2789, durable state file updated by `_ref_store` inside the
same lock. Terminal twins untouched — their refs are history.

## Verification

- Served checkout re-scan: **15 dup groups, 0 live-involved** (was 20/5).
- `GET /card/OPS-2785..2789` on live board-api each resolve to exactly
  the renumbered card id + new ref + correct column.
- Lint: with the 5 renumbered refs applied to the worktree card files
  (temporary edit, reverted after), `node scripts/ssot-validate-all.mjs`
  emits **zero ref warnings** — the 15 terminal×terminal groups are
  silent and no live collision remains. On the served checkout the same
  classification shows 0 live-involved groups. This worktree's own lint
  still prints the 5 warnings until idc03's renumber commit
  (93804b5abda) reaches origin and merges — expected ordering.
- `python3 -m pytest tests/board/test_card_set_ref.py` → 7 passed;
  `test_lane_routing_consistency.py` → 28 passed; `board-api.py
  --selftest` → ok.

## Caveats / follow-ups

- **The `/card-set` ref door is not live until `chaba-board-api.service`
  on idc03 restarts onto new code** — converge never restarts it
  (ansible/playbooks/unit-lifecycle.yml is the governed path). Until
  then `set:{ref:...}` answers 400. Not blocking: the burndown itself is
  already done via the hand-fix path.
- `do_create` still accepts an explicit `ref` without a uniqueness
  check — a create-time dup would only be caught by the lint. Worth a
  follow-up card if it recurs.
- "PR merged": dispatch close-out merges this branch; nothing pushed
  by this session.

spec_coverage:
  - item: "ENUMERATE — script the dup groups, classify all-terminal vs live-involved"
    status: done
    note: "scripts/board/ref-dup-audit.py committed; 20 groups found (card's 171 stale), 5 live-involved, classified per user column/archive"
  - item: "LIVE-INVOLVED FIX — fresh unique ref per live card via proper write path; check board-api ref-edit door; /card-set ref admission mirroring spec_verified precedent"
    status: done
    note: "door lacked ref edit → added /card-set ref admission (validated+unique+audited) AND renumbered the 5 live cards on idc03 under LOCK via alloc_ref → OPS-2785..2789, commit 93804b5abda; terminal cards untouched"
  - item: "LINT RESCOPE — ref_unique warns only on >=2 non-terminal sharing OR one live+terminal; terminal-terminal silent; check config.lint.ref_unique"
    status: done
    note: "ssot-validate-all.mjs rescoped; severities are warn|error only so live+terminal warns at floor; documented in ssot.kanban.yml card_schema + ssot.programs.yml"
  - item: "VERIFY — lint shows zero live collisions; /card/<ref> resolves unambiguously for every live ref; rule documented; PR merged"
    status: done
    note: "lint re-run with renumbered refs applied -> 0 ref warnings (terminal dups silent); all 5 new refs resolve via live GET /card/<ref>; rule in ssot.kanban.yml card_schema; branch merges via dispatch close-out"

lessons:
  - "board-api has no generic field door — /card-set is whitelist-only; new card fields need an explicit admission (meta_keys) + validation, mirror spec_verified."
  - "The served checkout's board-api module is importable for hand fixes: hold /tmp/board-api.lock, use load/save/alloc_ref/comms_add, then _commit_paths(rels,label) after release — dirty card files are autostash bait, commit promptly."
  - "alloc_ref's real high-water lives on idc03 (~/.local/state/chaba/board-api-ref.seq + .ref-seq), not in a worktree — never hand-pick ref numbers from a satellite checkout; the seed floor only protects AFTER merge."
  - "ssot-validate-all.mjs embeds Python in a JS template literal — avoid backslash line-continuations (JS eats them); f-string braces are safe, only ${ interpolates."
  - "Card ref dups: kanban/cards/archive/ is outside the lint's ref_map — live-vs-archive ref collisions are invisible to ref_unique but harmless for /card/<ref> (live wins)."
