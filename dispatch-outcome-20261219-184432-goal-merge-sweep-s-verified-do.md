# dispatch outcome — merge-sweep-auto-close-pending-approved-apply

## What changed

Implemented fix option (a) + the (c) flag, and closed the same hole in
the sibling close path:

- `scripts/board/merge-sweep.py`
  - New "approved-apply hold" section: `pending_apply_answer()` /
    `stale_apply_answer()` scan answered-but-unexecuted asks
    (requests[] + card-level `ask`, minus owned prefixes
    lab-review/merge-conflict/spec-compose). An ask counts as
    apply-type when intent words (apply/deploy/execute/ansible/
    playbook/systemctl/restart/install/upgrade/patch/cutover/go-live/
    push-to-prod) appear in the answer, in the exact option the answer
    resolved to, or — for bare assent answers (yes/option b/1) — in
    the ask text. Negated answers (reject/hold/do not/no…) veto.
  - `close_hold_reason()` now returns a hold when a fresh
    (< `MERGE_SWEEP_APPLY_ANSWER_DAYS`, default 14d) apply-type answer
    has no post-answer execution evidence (ansible-run/apply comms
    with a success token; `--check`/`check=True` lines don't count).
    Answer age comes from `ask.answered_at` or the `answered <rid>:`
    comms line; falls back to the request's `at`.
  - `drain_verified()` gives the apply-hold its own `apply_hold`
    sweep-stamp key (an earlier open-request `close_held` stamp can't
    swallow the explanation), and past the window the auto-close still
    proceeds but carries a `WARNING: answered apply …` suffix in both
    the comms note and `auto_close.note`.
- `scripts/ada/kanban-act.py` — `gate_hold_reason()` lazily imports
  merge-sweep and applies the same `pending_apply_answer()` gate, so
  the t2 auto_done_when drain can't bypass the hold merge-sweep just
  created. Degrades open if the module can't load.
- `tests/board/test_merge_sweep.py` — 7 new tests: hold on fresh
  apply answer, release on post-answer apply evidence, non-apply
  answer closes, negated answer closes, executed stamp closes, stale
  (>14d) answer closes WITH warning, card-level ask assent holds.

## Verification

- `pytest tests/board/test_merge_sweep.py` — 85 passed.
- `pytest tests/board/test_answer_sweep.py` — 49 passed (untouched).
- `pytest tests/board/test_kanban_act.py` — 18 passed.
- Replayed the real evidence card
  `idc02-aide-scope-exclude-volatile-data-d-7b63e1`: with comms
  truncated to the 2026-12-13 17:07 state both answered requests
  (`Approve: apply rescope AND stop current run`, `Apply idc02+mn01,
  stop stale scan`) evaluate `pending` and `close_hold_reason`
  returns the apply-hold — the card would have stayed in review
  instead of auto-closing. With today's comms (the 12-19
  `ansible-run … apply=True rc=0` line present) it correctly reads
  `clear`.

## Notes / non-goals

- Spec option (b) — spawning an execution task/card for answered
  apply-type requests — was not implemented: the gated applies are
  human-approved prod changes (ansible `-e …apply=true`), and the
  correct executor is the existing dispatch/manual path once a human
  sees the held card in review. The hold + warning surfaces exactly
  the triage gap that caused the 6-day burn.
- False-positive direction is safe: a missed apply-intent phrasing
  behaves like today (auto-close); a false hold parks a verified card
  in review with a one-line explanation, which is the designed
  undecidable-state surface.
- Window is env-tunable: `MERGE_SWEEP_APPLY_ANSWER_DAYS` (default 14).

lessons:
- requests[] entries carry no `answered_at` — only the card-level `ask` does; answer time must be recovered from the `answered <rid>:` comms line (newest match wins, `re-answered` resets it).
- merge-sweep's verified->done has TWO doors: its own drain_verified AND kanban-act's t2 auto_done_when drain — a gate added to only one is bypassable; kanban-act now lazy-imports merge-sweep's pending_apply_answer().
- flag_once sweep-stamps are once-per-key-ever: a card first held for open requests then answered into a different hold class needs its own stamp key (apply_hold vs close_held) or the second hold explains itself silently.
