# Dispatch outcome — gemini-live-1008-flaps-on-chaba-phone-te-53041b-spec-gap (attempt 2)

Spec-gap remainder card (auto-carded by merge-sweep from the parent
design dispatch 20261223-112230). One uncovered item: **(c)
notify_or_defer should queue delivery across reconnects instead of
dropping after caller timeout.**

Attempt 1 (devin-task-20261224-170840) exited 1 after ~14s CPU with no
commits and no remote branch — infra-level failure, nothing to salvage.
This attempt re-verified state and resolved the item as
**done-with-delegation**.

## Finding

Item (c) is already implemented and merged — under the impl card this
spec-gap chain was always pointing at:

- `ada-voice-notify-durability-across-gemin-c9a48b` (ADA-3138) delivered
  exactly this behavior: **L1** carries the old provider's
  `_pending_notifications` into the new provider at swap (order
  preserved, `_flush_soon` rescheduled) and **L3** adds session-level
  `sess['notify_parked']` (bounded ~20, drop-oldest, urgent-first)
  drained through `notify_or_defer` after each successful provider
  (re)connect — covering both the retry-exhaustion drop and the
  reconnect gap. Merged to ada-voice `origin/main` 2026-12-24 16:07 as
  `54555f90` (head `acfcf6a`), gates green (tool-lint clean, pytest
  2239p→2240p re-verified).
- Deploy-state sibling dispatch `20261225-015022` verified `acfcf6a` is
  already ff-merged into the idc03 ada-voice checkout (01:20 +07 today)
  but ada services last restarted 2026-12-24 15:52 — **prod still runs
  pre-fix code**. The restart is dispatch-guard-blocked and is the impl
  card's own separate spec item ("Deploy per repo AGENTS.md …
deploy-ada.sh on idc03"), tracked by
  `ada-voice-notify-durability-across-gemin-c9a48b-spec-gap` with open
  operator request `deploy-remainder-is-dispatch-guard-block-3c87f5`
  (suggested: operator runs the deploy script on idc03).

Per the speaker-quarantine delegation precedent, marking (c)
not-done/partial here would auto-card a duplicate of the live impl chain
on every merge-sweep; the item itself — queue delivery across reconnects
— exists in merged code. The only remainder (prod restart) belongs to
the impl card's deploy spec item, not to this spec item.

## Deliverables (this dispatch, chaba-side)

- Trail doc: `docs/ssot/jobs/ada/2026-12-25-gemini-live-specgap-c-notify-durability-delegation.yml`
- Delegation decision comment posted on `ada-voice-notify-durability-across-gemin-c9a48b` (board-api)
- Progress + resolution comms on this card

No chaba code change: `notify_or_defer`, `_pending_notifications`,
`_flush_soon`, and `provider_to_browser` all live in ada-voice; a chaba
patch would be unverifiable rot.

## Verification

- Impl card comms: merge `54555f90` → origin/main 2026-12-24 16:07,
  `verified: true`, spec L1–L3 match item (c) verbatim.
- Sibling dispatch comms (20261225-015022, ~30min before this session):
  fix in idc03 checkout, services pre-fix, operator request open.
- Parent outcome doc `dispatch-outcome-20261223-112230-recurring-gemini-live-websocke.md`
  spec_coverage: (c) was the only partial; (a)/(b)/(d) done there.

spec_coverage:
  - item: "(c) notify_or_defer should queue delivery across reconnects instead of dropping after caller timeout"
    status: done
    note: "delegated+merged: ada-voice acfcf6a/54555f90 (impl card ada-voice-notify-durability-across-gemin-c9a48b L1 carry-over + L3 notify_parked drain-on-reconnect); prod restart pending operator request deploy-remainder-is-dispatch-guard-block-3c87f5 on ada-voice-notify-durability-across-gemin-c9a48b-spec-gap — deploy is that card's spec item, not this item's"

lessons:
  - "A spec-gap remainder whose item merged under another repo's card resolves as done-with-delegation-note; do NOT re-implement or mark not-done (auto-cards a duplicate every sweep)."
  - "Dispatch exit=1 in <15s CPU with no remote dispatch/* branch = infra failure; check `git branch -r | grep <task_id>` before assuming partial work exists."
  - "'Merged but not live' splits cleanly: code-merge satisfies the parent spec item; the restart belongs to the impl card's own deploy spec bullet + its spec-gap card."
