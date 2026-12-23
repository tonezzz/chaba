# dispatch outcome — ada-kanban-queue-phantom-comms (ADA-1756)

## What was found

The hourly `tony: queue refused — attempt cap reached (2/2)` +
`ada: queued for processing` comm pairs on `kanban-selftest-71c594`
come from **two different write paths**, not a board-api bug:

1. `scripts/board/board-api.py` `do_action` (chaba) writes the refusal
   comm itself (`comms_add(card, frm, "queue refused — {reason}")`).
   `actor(body)` defaults `from` to `"tony"`, so ada-voice's
   `from`-less POST is attributed to tony — that is the refused half.
2. ada-voice `backend/tools.d/kanban.py` `_queue` POSTed `/action`,
   then **unconditionally** POSTed an audit `/comment`
   `"queued for processing"` from `ada`. board-api answers soft
   refusals (attempt cap, human-owned, classify-manual) and no-op
   states (already queued/running) with **HTTP 200** and the outcome
   in `message` — so the optimistic audit comm landed even when
   nothing queued. That is the phantom half.

Secondary effect worth knowing: `runner-agent.py`
`RETRY_REARM_TEXTS` counts the literal text `queued for processing`
as a deliberate re-arm — each phantom comm could forgive the per-card
retry ledger, feeding the hourly churn loop the card was filed for.

`opencode/ada_mcp.py` `ada_card_action` was checked and is NOT a
phantom source — it returns the raw `/action` result and posts no
audit comment.

## What changed (ada-voice repo — the actual deliverable)

Branch `fix/ada-1756-queue-phantom-comm`, PR
https://github.com/tonezzz/ada-voice/pull/30 :

- `17c6fe7` (prior session, already pushed): `_queue` reads
  `message` and only posts the audit comm when it starts `queued`;
  `already queued|running` -> idempotent ok, anything else ->
  `refused` with the board's reason, no `/comment` POST.
- `90609ac` (this session): same contract applied to `_move` —
  `already in <col>` -> ok/already, non-`moved to` messages
  (incl. `blocked — ...` merge-guard refusals) -> refused, no audit
  comm for a move that never landed.
- `tests/scenario_engine.py` FakeBoard `/action` now answers with the
  real board-api contract (`queued — kanban-dispatch will claim it` /
  `moved to <col>`) instead of `"{do} ok"`, which the prefix guards
  would read as refusals.
- `tests/test_kanban.py`: canned move messages updated to
  `moved to ...`; two new tests cover the move soft-refusal and
  already-in no-phantom-comm paths.

This chaba worktree carries **no code commits** — the fix lives in
ada-voice (clone `/tmp/ada-voice-ada1756`, pushed via the
`github-adavoice` SSH deploy key). No `integrations/ada-voice/` drop
was staged: the change is already on a real PR branch with CI, so a
patch copy would only be drift-prone record-keeping.

## Verification

- `pytest tests/test_kanban.py` — 89 passed (incl. 2 new move tests).
- `pytest tests/test_scenarios.py` — 33 passed (all YAML scenarios,
  incl. kanban_board_ops / kanban_move_gates / kanban_voice_card).
- Full `pytest tests/` — 2097 passed, 8 skipped; the only 6 failures
  were missing-dep artifacts of the minimal venv (fastapi stub vs
  real Route signature) and all pass with real fastapi installed.
- `scripts/scenario-schema-check.py` — 214 files, 0 violations.
- `scripts/tool-lint.py` — clean.
- ada-voice CI on `90609ac` — **green** (run 48087606203, all checks
  pass); PR #30 mergeable. The earlier red run was on the pre-merge
  head `17c6fe7`; merging current main fixed it.

Post-merge live check: `kanban-selftest-71c594` comms should stop
accruing `ada: queued for processing` after each
`queue refused — attempt cap` line once idc03 deploys the merge.

## Commits

- ada-voice `90609ac` fix(kanban): same phantom-comm guard for move
  soft refusals (ADA-1756) — pushed to
  `fix/ada-1756-queue-phantom-comm` (PR #30)
- this worktree: outcome doc only (deliverable is cross-repo)

lessons:
- board-api /action soft refusals return HTTP 200 with the outcome
  in `message` — any client that POSTs then unconditionally writes an
  audit comm will phantom-claim success; check the message prefix.
- `actor()` defaults `from` to `tony` — a from-less ada POST makes
  board-api's own refusal comms look like Tony acted; attribution and
  outcome are separate fields.
- Phantom `queued for processing` comms are not cosmetic:
  runner-agent RETRY_REARM_TEXTS counts that literal text as a
  re-arm, so bogus comms can forgive retry backoff.
- ada-voice clone in /tmp needs the `github-adavoice` SSH remote
  (id_ed25519_adavoice deploy key) — HTTPS push has no creds.
- merge-sweep's verified gate needs the outcome doc COMMITTED at the
  session branch head (`git ls-tree`), not just present in the tree.
