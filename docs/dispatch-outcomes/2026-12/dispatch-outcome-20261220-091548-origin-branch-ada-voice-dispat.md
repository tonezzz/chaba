# Dispatch outcome — ada-voice stranded dispatch branch 5055f33

Card: `ada-voice-stranded-dispatch-branch-5055f33`
Branch: `dispatch/20261220-091548-origin-branch-ada-voice-dispat`
Host: mn01

## What was found

Card `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456` was dispatched on
con01 with a **nested ada-voice worktree** inside a chaba dispatch
worktree. The session pushed its work to the ada-voice origin as
`dispatch/20261219-131111-repo-ada-voice-idc02-cascadepr` @ `5055f33`
("merge-sweep reconcile path" per its own comms). merge-sweep then
merged the **chaba-side** session branch (`a4bf0bae`), stamped the card
verified and auto-closed it at 13:23 — while the ada-voice head stayed
unmerged. `sweep_stranded_branches` only maps origin `dispatch/*` refs
to cards in `doing`/`review`, so once the card went terminal the
ada-voice branch became a permanent orphan. Attempt-3 (135101) confirmed
the state and no-op'd.

Verified live state at dispatch time: ada-voice `origin/main` =
`f23ebd6`, branch `5055f33` still on origin, `git merge-tree
--write-tree origin/main 5055f33` → **clean merge** (rc=0, no
conflicts).

## What changed (chose the "extend sweep" option)

`scripts/board/merge-sweep.py` — `sweep_stranded_branches` now also
collects `done`/`verified`-column dispatch cards with
`action.verified is True` ("verified_done") and routes their unmerged
origin `dispatch/*` heads through a new merge-only lane,
`_merge_verified_strand`:

- verified already proved delivery, so the lane runs `merge_strict`
  directly — no re-gate, no workflow-field writes on the closed card.
- The `action.repo` pin deliberately does NOT apply (a nested
  checkout's head lives on a different origin than the card's declared
  repo by construction — exactly this bug's shape).
- Live (`doing`/`review`) cards still claim branch names first.
- `parked` cards stay out — human-owned.
- Conflicts/shadows/merge errors surface as comms notes deduped per
  condition signature via a leading `[strand-*:…]` tag (`_strand_note`
  scans the card's own comms — `stamp()`/`flag_once()` refuse terminal
  cards on purpose). No `requests[]` is raised on a closed card.
- `_branch_cards` gained `runner_less=True` for the verified set so the
  ~380-card done+verified scan can't ssh-probe runner state per
  task_id-less card.

`tests/board/test_merge_sweep.py` — 4 new tests: verified strand lands
without touching card workflow fields; unverified-done and parked
cards ignored; conflict posts exactly one deduped comms note and no
request.

## End-to-end verification on live board data

Ran the real scan against this worktree's card set + live origins:

- `verified_done` = 381 cards; `dispatch/20261219-131111-…` maps to
  `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456` (done, verified).
- ada-voice origin has 12 unmerged `dispatch/*` refs — 10 map to no
  card (orphans, left alone), 1 is our target, 1 belongs to a live
  doing card (untouched by the new lane).
- chaba origin has 214 unmerged refs, ~15 mapping to done+verified
  cards — the first post-deploy sweep will drain those too (mostly
  already-landed-elsewhere heads → clean/empty merges or deduped
  conflict notes; that backlog drain is the intended effect).

`python3 -m unittest tests.board.test_merge_sweep` — **89 tests, all
pass** (incl. the 4 new ones).

## How it lands

Once this branch merges to chaba master and idc03's served checkout
pulls, the next merge-sweep tick (~15 min) will find `5055f33` on the
ada-voice origin, map it to the done+verified card, and merge it into
`origin/main` via `merge_strict`, posting a "landed stranded
verified-work branch" comms line on `ada-ocb-eval-flake-…`. No manual
push to ada-voice main was needed — the fix dogfoods itself. idc02's
ocb-eval staging checkout picks the commit up on its next pull/deploy.

## spec_coverage

```yaml
spec_coverage:
  - item: "merge 5055f33 into ada-voice main"
    status: partial
    note: "chose the spec's 'or extend sweep_stranded_branches' branch —
      the new lane lands it automatically on the first post-deploy sweep
      (mapping verified end-to-end on live data); not merged by hand"
  - item: "extend sweep_stranded_branches to reconcile branches whose
      card is done+verified with an unmerged head"
    status: done
    note: "_merge_verified_strand + verified_done scope in
      scripts/board/merge-sweep.py; 4 new tests, 89/89 pass"
```

## Follow-ups worth noting

- First post-deploy sweep will attempt ~16 verified-strand merges
  (15 chaba + 1 ada-voice). Expect a batch of "landed stranded
  verified-work branch" comms and possibly a few deduped
  strand-conflict notes on old done cards — that is the backlog drain
  working, not a regression.
- 10 ada-voice + ~199 chaba unmerged dispatch refs map to NO card —
  true orphans the sweep still won't touch (correctly; they need a
  human or a card).

lessons:
- Terminal cards refuse action.sweep stamps — stamp()/flag_once() are
  silent on done cards by design; dedup comms for closed cards by
  scanning the card's own comms for a leading [tag] instead.
- action.repo pin must not apply to nested-repo dispatch strands: the
  card's declared repo is the dispatch worktree's repo, but the pushed
  head can live on a nested checkout's origin.
- Mapping the ~380-card done+verified set needs runner_less=True —
  task_id_for's runner-agent state.json leg would ssh-probe per
  task_id-less card and stall the 15-min sweep.
- A dispatch can verify+close on the PRIMARY repo's merge while a
  nested checkout's branch stays unmerged — close-out evidence
  (exit_code + outcome doc) can't see the second repo's refs; only the
  origin-ref scan can.
