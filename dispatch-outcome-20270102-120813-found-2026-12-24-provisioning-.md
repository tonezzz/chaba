# Dispatch outcome — ada-voice CHABA_MODE session summary writes (OPS-3126)

## Summary

**no-op — the fix was already landed and deployed upstream.** Card
`ada-voice-chaba-mode-session-summary-wri-1c17d7` asks to skip
`ConversationMemory._update_summary()` MDDB/bank writes when
`CHABA_MEMORY=1` (guest mode) in the ada-voice repo. That exact change is
commit `31e95c3` (`fix(memory): skip _update_summary MDDB/bank writes in
CHABA_MEMORY guest mode`, authored 2026-12-29) on ada-voice `origin/main`,
landed via sibling card `ada-voice-land-chaba-mode-summary-deploy` and its
spec-gap remainder card.

## Verification evidence

- `git ls-remote` + shallow fetch of `tonezzz/ada-voice` `main`: commit
  `31e95c3` is an ancestor of `origin/main` (`f32a240`).
- Diff inspected: adds `from backend import chaba_memory; if
  chaba_memory.enabled(): return` at the top of `_update_summary()` in
  `backend/conversation_memory.py` (~line 962) — matches the card spec
  exactly.
- Deployed checkout on idc03 (`~/CascadeProjects/ada-voice`, the
  `WorkingDirectory` of `ada-guest.service`): `git merge-base --is-ancestor
  31e95c3 HEAD` → true (HAS_FIX); checkout at `36de34c`.
- Live journal: `journalctl --user -u ada-guest.service --since "7 days
  ago"` on idc03 → **0** occurrences of "unassigned memory bank" and **0**
  of `_update_summary`; service is `active`.

No code changes were made; no commits produced (correct for an
already-done spec).

spec_coverage:
  - item: "in CHABA_MODE skip _update_summary bank writes entirely (repo ada-voice)"
    status: done
    note: "commit 31e95c3 on ada-voice origin/main; chaba_memory.enabled() early return in _update_summary; deployed on idc03 and journal-clean for 7d"

lessons:
  - "Cross-repo dispatch cards can no-op: check git log of the target repo's origin/main for the fix commit before cloning/editing — this spec was already landed by a sibling land+deploy card."
  - "ada-voice deployed checkout on idc03 is ~/CascadeProjects/ada-voice (ada-guest WorkingDirectory); verify with merge-base --is-ancestor <fix-sha> HEAD."
