# Dispatch outcome — kanban-selftest-71c594 (KNB-1540), run 6

## What this was

Sixth dispatch of the kanban self-test card — third on **idc02**
(prior runs: mn01, idc02 ×2, tony-dell, con01). Card carries no `spec:`
block; the deliverable is loop verification, same as runs 1–5. This
run was handed the **same bogus prior failure** run 5 diagnosed:
`action.last_failure` still holds run-4's *success* text
(`exit=0 licenses=MIT, org.opencontainers.image.source=… | …service:
Consumed 26.725s CPU…`) — run 4 exited 0, merged (089188da), and
auto-closed cleanly.

## Why the bogus failure survived run 5's fix

Run 5 gated the two **promotion** doors (`board-api do_action retry`,
`answer-sweep apply_verb retry`) with `dr.result_is_failure()` — but
this card was re-armed 2026-12-02 21:25 via auto-close → plain
"queued for processing", **not** `do=retry`, so the stale field was
never cleaned. And the **consumption** side,
`dispatch_task.build_task_text`, still injected `last_failure`
verbatim into RETRY_RAILS with no success-text check — so any card
carrying historical pollution (however it got there) keeps getting a
fabricated "Prior failure" in every subsequent prompt.

## Fix (dispatch branch, not pushed)

- `scripts/board/dispatch_task.py` — `build_task_text` now reads
  `last_failure` into `lf` and clears it when
  `dispatch_repos.result_is_failure(lf)` is False (clean-exit token
  `exit=0`/`journal=success` present). Lazy optional import inside the
  function — same degrade-gracefully contract as answer-sweep: if
  `dispatch_repos` can't be imported (or lacks the predicate on an old
  checkout), the old pass-through behavior is kept. Effects:
  - `attempts == 0` + pollution-only `last_failure` → RETRY_RAILS no
    longer fires at all (previously it fired quoting journal noise).
  - `attempts > 0` + pollution → RETRY_RAILS still fires (real requeue
    signal) but `failure=` degrades to "(no detail — inspect the card
    comms)" instead of the bogus text.
  - Genuine failure records (no clean-exit token) pass through
    verbatim — unchanged.
  - Covers BOTH lanes at once: `kanban-dispatch.build_task` and
    runner-agent's devin path share `build_task_text`.
- `tests/board/test_build_task_regressions.py` — 3 regression tests:
  pollution + attempts=0 → no RETRY_RAILS; pollution + attempts=2 →
  fires with no-detail fallback; real failure → quoted verbatim.

`dispatch_task.py` is not manifest-pinned (resolved from checkout by
`dt_module()`/kanban-dispatch), so no `runner-tooling.manifest.json`
bump needed. `test_build_task_regressions.py` was deliberately NOT
added to `REPO_TESTS["chaba"]` — the file takes ~4min19s (unmocked
`lp.build_good` repo scan per test) and would blow the gate's 240s
timeout; it remains a manual/CI file as before.

## Self-test loop evidence (all live)

1. Re-queue — card auto-closed 19:59 (run 5 verified), re-queued
   21:25 (`queued for processing` ×2); `classified as devin` 21:25.
2. Defer — idc03 deferred twice: `host overloaded (5m load/core
   1.10 > 0.7)` and `push guard: no push:chaba label … can't land the
   branch` — both expected gates firing correctly.
3. Claim — idc02 `claimed` 21:25; `started
   devin-task-20261202-212632-kanban-selftest-created-via-us on idc02
   (dispatch)` 21:26. This session is that unit.
4. Heartbeat — `GET /queue` ~21:27: idc02 `age_s: 43, stale: false`,
   this unit listed under `hosts.idc02.active[]` and
   `claimed[]` (`status: running`, `host: idc02`).
5. Comms round-trip — `POST /comment` returned `{"ok": true}`; the
   attempt-6 entry is live in card comms.

## Result

Self-test PASS (sixth consecutive) **plus** the residual gap closed:
success-text `last_failure` can no longer pose as RETRY_RAILS'
"Prior failure" regardless of which re-arm path the card took.
Tests: `test_build_task_regressions.py` 19 passed (incl. 3 new),
`test_stalled_claim_lifecycle.py` 43 passed.

## How to verify

```
python3 -m pytest tests/board/test_build_task_regressions.py \
  tests/board/test_stalled_claim_lifecycle.py -x -q
# expect: 62 passed (file takes ~4min — ungated, pre-existing)

# behavior: build a card dict with action.last_failure='exit=0 …' and
# attempts=0 -> build_task_text emits no RETRY_RAILS; attempts=2 ->
# RETRY_RAILS with '(no detail — inspect the card comms)'.
```

## Notes

- This card's own `action.last_failure` still physically holds the
  run-4 success text — now harmless (ignored at prompt-build; a
  `do=retry` would also clean it). No migration needed; pollution
  self-heals on the next retry door.
- `attempts > 0` still triggers the RETRY_RAILS header ("the previous
  run did NOT merge/verify cleanly") even when the failure text is
  clean — accepted: attempts is a real requeue signal and the
  comms-trail instruction stays useful. If that header proves noisy,
  it's a separate tuning decision.
- Other `last_failure` consumers (render-board badge tooltip,
  qc-scoreboard stats) still show the raw text — cosmetic, left as-is.

lessons:
- Run-5's result_is_failure fix covered the two retry PROMOTION doors only — the CONSUMPTION side (dispatch_task.build_task_text) still quoted last_failure verbatim; non-retry re-arms (auto-close -> requeue) bypassed the cleanup entirely.
- dispatch_task.build_task_text is the single prompt composer for BOTH dispatch lanes (kanban-dispatch + runner-agent devin) — gate fixes there once, both lanes inherit.
- Lazy `import dispatch_repos as _dr` inside the function preserves the "primer/rails are advisory, never a claim blocker" contract — an old checkout without result_is_failure degrades to pass-through, not an import crash.
- tests/board/test_build_task_regressions.py takes ~4min (unmocked lp.build_good scans the repo per test) — do NOT add it to REPO_TESTS gate (240s timeout); it's a manual/CI file.
- When a dispatch prompt says "the previous run did NOT merge/verify cleanly", check action.last_failure for 'exit=0' before believing it — success journal tails still pollute cards re-armed without do=retry.
