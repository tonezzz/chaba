# Dispatch outcome — kanban-selftest-71c594 (KNB-1540), run 5

## What this was

Fifth dispatch of the kanban self-test card — first on **con01**
(prior runs: mn01, idc02 ×2, tony-dell). Card carries no `spec:` block;
the deliverable is loop verification, same as runs 1–4. This run was
different: the dispatcher's RETRY_RAILS reported a **bogus prior
failure** — `action.last_failure` held run-4's *success* result text
(`exit=0 licenses=MIT, org.opencontainers.image.source=… | …service:
Consumed 26.725s CPU…`). Run 4 actually exited 0, merged (089188da),
and auto-closed cleanly.

## Root cause found and fixed

`action.result` is the last run's **outcome text**, not a failure
record — `runner-agent.collect()` formats a clean exit as
`exit=0 <journal tail>` and lane closeouts may prepend a
`{"tokens":…}` fragment. Both retry doors promoted it unconditionally:

- `board-api.py do_action(verb="retry")` — `prev = a.pop("result");
  a["last_failure"] = prev` — is the human re-arm path (resets
  attempts).
- `answer-sweep.py apply_verb("retry")` — same promotion on the
  answer-driven requeue path.

So `do=retry` on a card whose last run **passed** fabricated
`last_failure`, and `dispatch_task.build_task_text` injected
"the previous run did NOT merge/verify cleanly. Prior failure:
exit=0 licenses=MIT…" into the next session's prompt — exactly what
this session was handed. This is also how run-4's prompt got its own
stale `exit=0 were posted to the card…` "failure".

### Changes (dispatch branch, not pushed)

- `scripts/board/dispatch_repos.py` — new `RESULT_OK_RE` +
  `result_is_failure()` predicate: a result is failure evidence unless
  it carries a clean-exit token (`exit=0` / `journal=success`,
  unanchored to survive the `{"tokens":…}` prepend).
- `scripts/board/board-api.py` — retry promotes `result`→`last_failure`
  only when `result_is_failure(prev)`; when the last run exited clean
  it drops `last_failure` **only if that too is success-text
  pollution** — a real recorded failure (merge/test-gate hold) is kept.
- `scripts/board/answer-sweep.py` — same contract in `apply_verb`
  retry; falls back to promote-always when the optional `dr` import is
  unavailable.
- `tests/board/test_stalled_claim_lifecycle.py` — 4 regression tests:
  success result not promoted, token-frag-prefixed success, stale
  success-pollution dropped, real failure kept.
- `scripts/board/dispatch_repos.py` TEST_COMMANDS — added
  `test_stalled_claim_lifecycle.py` (~7s) to the chaba merge gate; it
  covers exactly the retry/claim path this change touches.
- `scripts/devin/runner-tooling.manifest.json` — dispatch_repos sha256
  pin bumped (pin contract requires same-commit update).

## Self-test loop evidence (all live)

1. Re-arm — tony `retry requested` 18:59 (attempts reset 2→0);
   con01 `claimed` 18:59; dispatch started 19:02.
2. First con01 run for this card — new host in the loop.
3. Heartbeat — `GET /queue` ~19:1x: con01 heartbeat fresh, this unit
   `devin-task-20261202-190207-kanban-selftest-created-via-us` under
   `active[]`; idc02 also active on another card.
4. Comms round-trip — `POST /comment` returned `{"ok": true}`; the
   attempt-5 entry is live in card comms.
5. Merge-sweep note at 19:02 (`no served checkout for repo '?'`) is
   stale-sweep noise about run-4's already-merged branch, unrelated.

## Result

Self-test PASS (fifth consecutive) **plus** a real bug fixed: the
false "prior failure" injection is gone at both retry doors. Gate
suite: 371 passed (`pytest` over the chaba TEST_COMMANDS list incl.
the newly gated lifecycle file). One unrelated pre-existing failure
exists in the wider suite — `test_control_pane_projection.py` expects
`stacks/web/public/apps/board2/index.html`, a generated artifact not
present in this worktree (fails on the clean tree too; not gate-listed).

## How to verify

```
# gate suite (what merge-sweep runs):
python3 -m pytest tests/board/test_merge_sweep.py \
  tests/board/test_dispatch_close_out.py tests/board/test_claim_order.py \
  tests/board/test_queue_time_classify.py \
  tests/board/test_runner_agent_lane.py \
  tests/board/test_runner_agent_reconcile.py \
  tests/board/test_worktree_gc.py tests/board/test_runner_push_guard.py \
  tests/board/test_board_api_mutations.py \
  tests/board/test_board_api_liveness.py tests/board/test_kanban_act.py \
  tests/board/test_wiki_extension.py \
  tests/board/test_board_api_action_persistence.py \
  tests/board/test_runner_tooling_contract.py \
  tests/board/test_stalled_claim_lifecycle.py \
  tests/test_ssot_validate_refs.py -x -q
# expect: 371 passed

# behavior: do=retry on a card whose action.result='exit=0 …' must NOT
# set action.last_failure (see the 4 new lc-retry-* tests).
```

## Notes

- Cards already carrying success-text `last_failure` pollution get
  cleaned on their next `do=retry`; no migration needed.
- `dispatch_task.py` RETRY_RAILS itself still fires on
  `attempts > 0 or last_failure` — with clean fields it now only fires
  on real evidence.
- Residual edge: a failure result whose journal tail happens to
  contain a standalone `exit=0`/`journal=success` token would be
  classified as success — accepted trade-off vs. the guaranteed false
  positive on every kk_mac_local success (token-frag prepend).

lessons:
- `action.result` is outcome text (`exit=0 <journal tail>`), NOT a failure record — never promote it to `last_failure` without `dr.result_is_failure()`.
- `do=retry`/`apply_verb(retry)` are TWO retry doors (board-api resets attempts, answer-sweep increments) — fix both or the bug survives on the answer path.
- runner-agent lane closeouts PREPEND `{"tokens":…}` to result — success patterns must be unanchored searches, not `^`-anchored.
- Editing `scripts/board/dispatch_repos.py` requires bumping its sha256 in `scripts/devin/runner-tooling.manifest.json` same-commit (test_runner_tooling_contract pin).
- The chaba merge gate is a curated file list in `TEST_COMMANDS` — new fast test files covering gated code should be added to it.
