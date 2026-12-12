# dispatch outcome — answer-sweep-consume-gap

## What changed

Closed the gap between "request answered" and "card advances" in
`scripts/board/answer-sweep.py` + emitters, commit `8c5e7e3df1b` on
`dispatch/25691212-192911-goal-close-the-gap-between-req` (6 files,
+574/-26). Trail: `docs/ssot/jobs/kanban/2026-12-12-answer-sweep-consume-gap.yml`.

1. **Decision answers now re-arm the card.** New
   `deadletter_ready()`/`consume_deadletters()` in answer-sweep.py:
   when every ask on a card is resolved, `awaiting_action` is set, the
   card is dispatch-typed and unarmed, and the only residue is
   answered-but-unexecuted asks with no verb mapping — the answers ARE
   the marching orders. The sweep composes `spec:` mechanically when
   empty (`compose_spec()`: title/goal/note/brief + every answered
   ask→answer verbatim, spec-compose asks excluded) and re-arms via
   `apply_verb` — honoring a pending `retry` answer (attempts reset)
   and respecting the attempt cap otherwise. Pending close/hold answers
   block the auto-queue (they're triage, not marching orders); a
   same-pass `hold` execution also blocks it. Phase-1
   `raise_spec_compose` remains as the fallback for the degenerate
   compose-empty case; `--dry-run` marks `+consume`.

2. **spec-compose can no longer close on an empty spec.** Both doors
   verify: answer-sweep `triage_card` noop stamping AND board-api
   `_exec_option_action` refuse to stamp `executed` for a
   `spec-compose-*` ask resolving `action:none` ('spec-written') while
   `spec:` is empty — the ask stays for the sweep's auto-compose.
   `_exec_option_action` also now verifies the post-`do_action` STATE
   (status/column) instead of matching refusal message prefixes —
   'parked at attempt cap' and the new 'queue refused' shapes used to
   stamp executed on refused transitions (same defect class, found
   while wiring the guard).

3. **Queue backstop.** `dr.specless_answer_gap()` (new shared helper
   in dispatch_repos.py, mirroring `pending()` ownership rules) is
   enforced in board-api `do_action` queue|retry AND mirrored in
   answer-sweep `apply_verb` queue|retry (the second queue door —
   KNOWN_PITFALLS): refuse while `spec:` is empty AND
   answered-unexecuted asks remain, with awaiting_action + comms. A
   composed or human-written `spec:` passes.

## Result / verification

- `tests/board/test_answer_sweep.py`: 49 passed — new `ConsumeGap`
  class (ready-state matrix, compose+queue, spec-ful skip, retry
  honored, cap-defer keeps spec, spec-compose exclusion, spec-compose
  none-verify) plus rewritten e2e (consume-then-raise-fallback).
- Simulated on the real `mcp-devin-lane-coverage` card: spec composes
  with Tony's actual decision inlined; queue DEFERs at attempt cap 2/2
  but `spec:` is kept — the next `do=retry` now passes the spec-gap
  guard (previously it re-armed spec-less).
- Full `tests/board/` suite: only unrelated failures —
  `test_control_pane_projection` (generated `board2/index.html`
  absent in worktree), `test_fleet_host_parsing` x3 (SSOT data drift;
  `fleet_capabilities()` byte-identical HEAD vs change),
  `test_runner_agent_retry` x2 (/tmp tmpfs 2.0G < 2048MB claim-gate
  floor — all 16 pass with `WAITING_DISK_MIN_MB=0`).
- `test_runner_tooling_contract` required the dispatch_repos sha256
  pin bump in `runner-tooling.manifest.json` — done, green.

## Boundaries (deliberate)

- Attempt cap still gates: a capped card gets `spec:` composed but
  stays flagged for a human `do=retry` — fresh-budget resets are not
  autonomously granted except when a pending answer literally said
  'retry'.
- kanban-dispatch/merge-sweep auto-retry loops re-arm cards that
  already ran (bounded by caps) and were left unguarded; the backstop
  covers the fresh-arm doors.
- Non-dispatch-typed cards (e.g. rebuild-gesture-control has spec but
  no action.type) are out of scope — nothing to arm.
- Once merged, the kanban-sync tick's board-janitor picks it up
  (answer-sweep runs every ~15min); `mcp-devin-lane-coverage` will
  compose spec + stay flagged at cap → one `do=retry` arms it with a
  real spec instead of title+note.

lessons:
- answer-sweep apply_verb is a SECOND queue/retry door — every do_action guard must be mirrored there or answered requests bypass it.
- Response-time option actions in board-api (_exec_option_action) detect refusals by do_action message PREFIXES — new refusal shapes ('queue refused —', 'parked at attempt cap') slip through and stamp executed; verify post-state instead.
- dispatch_repos.py is a pinned runner tool — any edit requires the sha256 bump in scripts/devin/runner-tooling.manifest.json in the same commit (test_runner_tooling_contract enforces).
- answer-sweep's spec-compose 'spec-written' option (action:none) resolves via the generic noop path — option-action:none needs per-request-id verification when the ask asserts a precondition (spec non-empty).
- /tmp on tony-dell is a small tmpfs — runner-agent claim-gate disk floor (WAITING_DISK_MIN_MB=2048) makes tests flaky when it's >97% full; environmental, not code.
