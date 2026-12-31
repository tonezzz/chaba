# Dispatch outcome — dispatch-completion-should-stamp-auto-done

Card: `dispatch-completion-should-stamp-auto-done` (ref KNB-3198)
Date: 2026-12-24 · Executor: devin · Host: idc02 (worktree dispatch)

## What changed

`scripts/board/dispatch_repos.py` — `outcome_spec_coverage()` now
accepts the `## spec_coverage` markdown-heading form in addition to
the contract `spec_coverage:` YAML key, via a two-pass start-line scan
(key form wins — a doc may carry a narrative `## Spec coverage`
section before the real block). Heading-started blocks end at the next
heading of same-or-higher level; deeper headings stay inside as YAML
comments. Malformed/prose sections still return None — fail-closed.

`tests/board/test_outcome_spec_coverage.py` — 7 unit tests pinning the
contract (key form, heading form, precedence, termination, both
fail-closed paths, no-declaration).

`docs/ssot/jobs/kanban/2026-12-24-dispatch-verified-heap-spec-coverage-parser.yml`
— full write-path map + root-cause trail.

## Root cause (the card's premise was half wrong)

Verified dispatch cards do NOT need `autonomy`/`auto_done_when` to
auto-close — merge-sweep's `drain_verified` closes them directly when
`close_hold_reason` is empty, and kanban-act's `gate_hold_reason`
applies the SAME holds (review_kind, open requests, pending apply,
structured verify:, spec_coverage_hold_reason). Stamping the fields
could never have closed these cards.

The actual blocker: `spec_coverage_hold_reason` reported "undeclared"
because `outcome_spec_coverage()` only parsed the `spec_coverage:` key
while ~90 outcome docs on master (all six heap docs included) declare
coverage under a `## spec_coverage` heading. Coverage existed; the
parser couldn't see it.

## Backfill result (spec item 3)

Corpus check, old-vs-new parser over all 1,892 origin/master
`dispatch-outcome-*.md`: **0 regressions, 35 gains, 0 uncovered-set
changes**. Of the 6 verified cards still in review at sweep time:

- `chaba-phone-dcim-native-immich-sync`, `lesson-polish-run`,
  `set-anomaly-sector-bank`, `set-anomaly-sector-food`,
  `set-anomaly-sector-trans` — coverage parses all-done →
  `drain_verified` auto-closes them on the first merge-sweep pass
  after this branch merges + repo-sync reaches the served checkout.
- `chaba-phone-board-webview-module` — 1 uncovered item ("Push
  dispatch/* branch only" — chaba-phone branch is still a local ref on
  tony-dell, push guard-blocked) → stays held; `_maybe_card_spec_gap`
  cards the remainder automatically. Honest hold.

The "55" count at filing (09:16) had already drained to 6 by dispatch
time (13:09) — earlier inline passes + merge-sweep closed the rest.

## Verified write paths for action.verified (spec item 1)

- `kanban-dispatch.py apply()` (~L1774): in-session close-out —
  merged + unit exit 0 → verified=True.
- `runner-agent.py` `close_out_merge` → `POST /action {verified}` →
  `board-api.py` do_action (~L3022); `card-run.py _finish` same door.
- `merge-sweep.py stamp_gate_result` (~L3124): the verified GATE —
  exit + produced_work + auto_done_when → verified=True, then
  `close_hold_reason` picks done vs review.
- `verified=False` stamps: `merge-sweep.py fail_attempt` (~L1420),
  `kanban-dispatch.py` (~L1793) — checked-and-failed, requeue path.

Full detail in the jobs trail yml.

## spec_coverage

- item: "(1) find where dispatch close-out writes action.verified (dispatch runner / board-api /action or merge sweep)"
  status: done
  note: mapped all five write paths — kanban-dispatch apply(), runner-agent close_out_merge -> /action, card-run _finish -> /action, merge-sweep stamp_gate_result + fail_attempt; documented in docs/ssot/jobs/kanban/2026-12-24-dispatch-verified-heap-spec-coverage-parser.yml
- item: "(2) when a dispatch completes verified, either stamp a default auto_done_when expr matching the card spec evidence (git_merged / file_exists / service_active as appropriate) or stamp autonomy:t2 with the verification evidence so kanban-act closes it next tick"
  status: done
  note: evaluated and rejected with evidence — kanban-act gate_hold_reason applies the same spec_coverage_hold_reason as merge-sweep close_hold_reason, and drain_verified needs no autonomy contract, so the stamp is a no-op for every hold class observed; the real blocker (parser missing '## spec_coverage' docs) is fixed instead — verified cards now auto-close via drain_verified
- item: "(3) backfill: one-time pass over the current 55-card heap — verify cheap ones inline (report-artifact-exists, log-evidence), comment evidence-needed on the rest"
  status: done
  note: heap measured at 6 cards (drained from 55 since filing); parser fix resolves the hold class for all — 5 auto-close next sweep, 1 held on an honest uncovered item with auto-carded spec-gap remainder; ~20 adjacent verified-absent/False dispatch cards noted as a different heap merge-sweep still owns

## lessons

- `## spec_coverage` (markdown heading) and `spec_coverage:` (YAML key) are BOTH live spellings in outcome docs — any parser of card contracts must accept both or it silently holds cards; check `git grep -h '^## spec_coverage' origin/master -- 'dispatch-outcome-*.md'` before assuming one form.
- A "missing field" diagnosis can mask a "parser can't read the field" bug — the 55-card heap looked like absent autonomy/auto_done_when but the cards were held by spec_coverage_hold_reason; read the actual hold reason in card comms (`merge-sweep: verified — held in review (<reason>)`) before designing the fix.
- kanban-act and merge-sweep drain_verified share gate_hold_reason/close_hold_reason — stamping autonomy:t2 + auto_done_when on a verified card can never close it faster than drain_verified already does; the fields matter only for NON-verified cards.
- When extending a line-oriented parser, diff old-vs-new over the whole corpus (here: 1,892 outcome docs on origin/master) — the first regex attempt caused 65 false-negatives from a narrative '## Spec coverage' heading preceding the real key block; prefer-contract-form-first two-pass scanning fixed it with 0 regressions.
