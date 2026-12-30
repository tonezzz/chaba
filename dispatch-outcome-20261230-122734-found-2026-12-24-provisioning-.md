# Dispatch outcome — ada-voice CHABA_MODE session-summary KeyError spam (OPS-3126 / ADA-3238)

Card: `ada-voice-chaba-mode-session-summary-wri-1c17d7` (re-dispatch of the
parent card; the code fix was completed by dispatch 20261229-203200 and the
landing was carded as OPS-3738 by the 20261230-110811 spec-gap run).

## What I verified this pass (no code change needed)

- **Fix still stranded, still clean:** commit `bfe62e5b` remains on
  tony-dell `~/CascadeProjects/ada-voice` branch
  `dispatch/20261229-203200-chaba-mode-session-summary` (8-line early return
  on `chaba_memory.enabled()` at the top of
  `ConversationMemory._update_summary()`, parent `3579cb55`). tony-dell
  checkout is clean on `main` (behind origin by 4).
- **Not on origin:** `git ls-remote origin main` = `4b42784`;
  `backend/conversation_memory.py` on `origin/main` has no
  `chaba_memory` gate — file untouched upstream since the patch base, so
  the committed patch still applies clean.
- **Landing vehicle in flight:** OPS-3738
  (`ada-voice-land-chaba-mode-summary-deploy`) is `action.status: queued`
  with `repo: ada-voice`, `deploy: {target: ada-voice-prod}`, full land
  spec + patch pointer. Dispatcher comms show active placement attempts —
  transient deferrals only (tony-omen disk headroom 0–197MB < 2GB floor,
  tony-dell/tony-macbook fleet devin concurrency cap, staggered release
  windows). Not stuck, just waiting for a host slot.
- **Delivery material on master:** the `git format-patch` of bfe62e5b is
  committed at
  `docs/ssot/kanban/attachments/ada-voice-chaba-mode-session-summary-wri-1c17d7/chaba-mode-summary-bfe62e5b.patch.txt`
  (verified ancestor of `origin/master` — the spec-gap dispatch's commit
  `c5d1f7361a5` merged).
- No `answers.jsonl` entries this run; no new card comms requiring action.

## Result

`no-op: fix already implemented and verified stranded-but-clean; landing +
prod deploy are owned by queued OPS-3738 (dispatcher placing it now).
Re-implementing or self-landing from this session would race the queued
card and re-hit the dispatch-guard push wall.`

Card comms posted with the same status. Nothing to commit in this worktree.

## How to verify after OPS-3738 lands

- `git -C <ada-voice clone> log origin/main --oneline | grep -i summary`
  or check `backend/conversation_memory.py` on main for the
  `chaba_memory.enabled()` early return.
- Live proof on idc03: next `ada-guest.service` session end shows no
  `KeyError` / `unknown or unassigned memory bank` in
  `journalctl --user -u ada-guest.service` (unit retains only recent
  boots — check promptly after a guest session).

spec_coverage:
  - item: "in CHABA_MODE skip _update_summary bank writes entirely"
    status: done
    note: "bfe62e5b committed on tony-dell dispatch branch (verified still clean onto origin/main 4b42784); not yet on main — landing owned by queued OPS-3738"
  - item: "Repo: ada-voice (edit on tony-dell, push origin main)"
    status: partial
    note: "edit done on tony-dell as specified; push/merge gated by dispatch-guard by design and delegated to OPS-3738 close-out (queued, dispatcher placing)"

lessons:
  - Repeat dispatches of an already-fixed card should verify-then-no-op fast: check `git ls-remote`/file content on the target repo's main before doing anything.
  - OPS-3738 placement deferrals (tony-omen disk 0MB, fleet concurrency cap) are transient resource waits, not a stuck queue — check card comms before assuming the land vehicle died.
  - `git ls-remote origin main` + `git show origin/main:<file>` from any ada-voice clone is enough to verify landing state; no ssh needed.
