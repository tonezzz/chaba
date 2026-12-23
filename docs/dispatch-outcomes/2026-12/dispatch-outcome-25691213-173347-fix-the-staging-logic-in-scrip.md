# Dispatch outcome — classifier-staging-impossible-envelopes (OPS-2338)

Attempt 2. Attempt 1 died on tony-macbook with zero commits; this run
landed the deliverable on `dispatch/25691213-173347-fix-the-staging-logic-in-scrip`
(commit `68cf1f25c49`, not pushed — dispatch close-out owns that).

## What changed

**Work-type gate (spec point 1 — the real fix).** The queue-time
staging path (`board-api do_action queue` →
`dispatch_repos._lane_envelope_plan`) could fabricate stage:S3
`action.lane_envelope`s for branch/code-class work the lane can never
execute: the staged window only admits `read_only`/`report` (writable
roots `evals/opencode-lane/out/` + `reports/`) and `branch-code` is
`status:disabled` until S5. `KK_MAC_MUTATING_RE` caught imperative
verbs but missed code intent phrased around nouns ("edit the
classifier", "update board-api", "change scripts/x.py").

- `scripts/board/dispatch_repos.py` — new `lane_code_intent()` +
  `STAGED_CODE_*` regexes: explicit class markers (branch-code, code
  change/class/work, source code, codebase, writes outside the lane
  roots) OR a change-verb (`edit|update|change|revise|amend|correct|
  repair|rebuild|extend|adjust|tweak|rewrite|create|build` — the gap
  verbs `KK_MAC_MUTATING_RE` deliberately lacks) within 60 chars of a
  code surface (code nouns, `*.py/.sh/.yml` names, repo paths outside
  the writable roots). Guards: inflection-safe verb forms (`chang`
  doesn't hit "changelog", `edit` doesn't hit "editor"), trailing `\b`
  (no match inside `create_issue`), lookbehind (no match inside
  `devin-desktop-update.yml`), attributive-noun exclusion ("ansible
  change procedure" isn't a verb), and a same-clause negation guard
  ("no service changes" / "no production agent changes" are the
  lane's own constraints). Deliberately recall-biased: a false
  positive costs one `executor=devin` fallback; a false negative
  stages an impossible envelope that burns admission retries.
- `_lane_envelope_plan` returns `(None, "code-intent")` right after
  the existing `mutating-intent` check; `lane_envelope_fallback`
  then pins `executor=devin` for free_lane cards with no other lane
  evidence, and the reason lands verbatim in queue comms — the
  "visible note" the spec asked for.
- `scripts/board/board_views.py` — `_staged_code_intent()` lazy-
  imports `dr.lane_code_intent` (fails open: the
  `/board/envelope-draft` path writes nothing; the queue path is the
  hard gate) and `build_staged_action` emits a work-type-gate problem
  and builds NO `lane_envelope` for code-class cards — closing the
  second staging door the card named.
- `scripts/devin/runner-tooling.manifest.json` — sha256 pin bumped
  for dispatch_repos.py (pre-commit gate requirement, same commit).
- `docs/ssot/jobs/board/2026-12-13-classifier-staging-work-type-gate.yml`
  — decision/runbook trail per dispatch rails.

**Spec point 2 — verified, no code needed.** While idc02's lane sits
below S3, the claim-side `_staged_lane_defer` (runner-agent.py:2210)
already treats `wrong_stage`/`quota_exceeded`/`kill_switch` as
transient and holds the card queued with a board-visible note — no
attempt burned (covered by
`test_executor_contract.test_staged_envelope_wrong_stage_defers_without_attempt`).
Lane stage state is per-host on idc02, so a static queue-side
suppression flag was judged unnecessary: the defer already prevents
the burn and the staged envelope becomes usable the day the lane
promotes. Documented in the jobs yml `notes:`.

**Spec point 3 — regression test.**
`test_code_change_card_gets_no_envelope` queues a code-change card
end-to-end (phrased to dodge `KK_MAC_MUTATING_RE`) and asserts no
`action.lane_envelope` + `executor=devin` + `code-intent` in comms.
`test_read_only_card_naming_code_paths_still_stages` locks the
false-positive guard. `LaneCodeIntentTest` covers the detector and
the fallback reason slug.

## Result / DONE check

- Queuing a code-class card produces no opencode envelope → YES
  (`code-intent` refusal → devin fallback; verified by unit test and
  a live-board scan: 32 currently-free_lane cards flag, all spot-
  checked as genuine code/config work; read-only audits like
  conformance-sweep-* and investigations pass).
- Queuing a genuine report-class card still stages correctly → YES
  (existing + new tests; `/board/envelope-draft` verified manually).

## How to verify

```
python3 -m pytest tests/board/test_lane_envelope_staging.py -x -q   # 57 passed
python3 -m pytest tests/board/test_executor_contract.py \
    tests/board/test_queue_starvation.py -x -q                      # 172 passed
python3 -m pytest tests/board/test_queue_time_classify.py \
    tests/board/test_codemod_lane_gate.py \
    tests/jev/test_lane_classify_probe.py -x -q                     # 83 passed
```

Also: `git show 68cf1f25c49`, and on the board watch the next
free_lane queue — code-class cards now log
`lane_envelope not staged (code-intent) — fell back to executor=devin`.

## Notes for review

- The detector is intentionally recall-biased; borderline cards
  (e.g. nesttools-dead-tools-pruning, job-install-verify-donewhen)
  now route executor=devin instead of holding/burning — safe
  direction, slightly higher devin spend on ambiguous cards.
- `board_views` fails OPEN if `dispatch_repos` isn't importable —
  acceptable because envelope-draft writes nothing; the queue path
  is the enforcement point.

lessons:
  - KK_MAC_MUTATING_RE is a flat verb list shared with kk_mac_route — it deliberately excludes write/edit/produce, so code work phrased as "edit/update/change <code noun>" walked straight through to envelope staging; noun-gated verb proximity is the pattern that separates "update the classifier" (code) from "update the report" (lane output).
  - Regex traps hit while building the detector: 'chang'\w* matches the noun 'changelog', 'edit'\w* matches 'editor', verb regexes without a trailing \b match inside 'create_issue', and hyphenated filenames like 'devin-desktop-update.yml' contain verb-shaped tokens — inflect the alternatives and bound both sides.
  - 'no service changes' / 'no production agent changes' are the lane's own constraints, not work intent — a same-clause negation guard (negation + <=4 words before the verb, no sentence punctuation between) is required or read-only specs self-flag.
