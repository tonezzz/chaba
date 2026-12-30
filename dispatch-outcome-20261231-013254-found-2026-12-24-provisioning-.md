# Dispatch outcome — ada-voice-chaba-mode-session-summary-wri-1c17d7 (attempt: idc02 20261231-013254)

Date: 2026-12-31 · Card: ada-voice-chaba-mode-session-summary-wri-1c17d7 (ADA-3238 / OPS-3126)

## Finding: already landed — no code change needed this session

The bug fix requested by this card's spec is **already on ada-voice
`origin/main`**:

- Fix commit `31e95c3` — `fix(memory): skip _update_summary MDDB/bank writes
  in CHABA_MEMORY guest mode` — adds a `chaba_memory.enabled()` early return
  at the top of `ConversationMemory._update_summary()`
  (`backend/conversation_memory.py` ~line 962), before any MDDB
  summary/session-doc/candidate work. Verified via `git show 31e95c3` and
  `git merge-base --is-ancestor 31e95c3 origin/main` → ON origin/main.
- Merge commit `89638f8` brought it (plus the land-dispatch's outcome doc
  `80e22ab`) onto `origin/main` at ~00:17 +0700 today.
- Content verified byte-level against the canonical patch: the landed diff
  is `backend/conversation_memory.py` only, +8/-0, matching the stranded
  tony-dell commit `bfe62e5b` that this card's answered request referred to.

Landing path: sibling card `ada-voice-land-chaba-mode-summary-deploy`
(OPS-3738, repo=ada-voice) operationalized Tony's 2026-12-29 answer
("push branch, merge to main, run canonical ada deploy on idc03"). Its
dispatch `20261231-001621-land-deploy-dispatch-carries-d` (tony-macbook)
git-am'd the patch clean and pushed; merge-sweep landed it on origin/main.

## Deploy status — gated, not this session's call

The deploy half of the answered request is owned by
`ada-voice-land-chaba-mode-summary-deploy` (column: review, verified:true).
Its `deploy:{target: ada-voice-prod}` gate is in `status: preflight` with an
**open board request** `deploy-ada-voice-land-chaba-mode-summary-deploy`
(suggested: hold) awaiting Tony's approve before
`~/.local/bin/deploy-ada.sh` runs on idc03 and restarts the pwa_server lanes
including ada-guest (:8011). Dispatch-guard also forbids deploy scripts /
remote restarts in-session. Until that request is approved, ada-guest will
keep logging the KeyError at session end — expected, not a regression.

Post-deploy verification (for whoever approves/runs it):
`journalctl --user -u ada-guest.service` on idc03 should show no
`unknown or unassigned memory bank` KeyError at session end; smoke:
`CHABA_MEMORY=1 python3 -c "import asyncio; from
backend.conversation_memory import ConversationMemory;
asyncio.run(ConversationMemory('smoke')._update_summary())"` returns
immediately with no MDDB/bank access (already smoke-verified by the land
dispatch — 117 memory tests passed, tool-lint clean).

## spec_coverage

```yaml
spec_coverage:
  - item: "Fix: in CHABA_MODE skip _update_summary bank writes entirely (backend/conversation_memory.py)"
    status: done
    note: "landed as ada-voice 31e95c3 on origin/main @89638f8 — chaba_memory.enabled() early return, verified in this session"
  - item: "Repo: ada-voice, edit on tony-dell, push origin main"
    status: done
    note: "push+merge completed by sibling land dispatch 20261231-001621; origin/main confirmed this session via fetch"
  - item: "run canonical ada deploy on idc03 (restart ada-guest) — from answered request fix-is-committed-on-tony-dell-ada-voice-a6593c"
    status: not-done
    note: "owned by ada-voice-land-chaba-mode-summary-deploy deploy:{target: ada-voice-prod} preflight — board request open awaiting Tony; dispatch-guard forbids in-session deploys"
```

## lessons

- When a card's fix was already landed by a sibling land+deploy card, the
  right close-out is verify-on-origin + name the remaining gate — not a
  duplicate patch or an out-of-band deploy.
- `git merge-base --is-ancestor <sha> origin/main` in the idc02 staging
  checkout (`~/CascadeProjects/ada-voice`, fetch-only) is a fast way to
  confirm ada-voice landings without touching tony-dell.
- Deploy-gated ada-voice cards leave a tell: `deploy.status: preflight` +
  an open `/request` on the land card — check that before treating a
  "not deployed" journal symptom as a fix failure.
