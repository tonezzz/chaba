# dispatch outcome — board-api-session-delivery-task-id

Card: `board-api-session-delivery-task-id` — board-api session delivery
skipped on missing `action.task_id`.

## What changed (commit c6f7f59b9e7 on dispatch/20261213-173808-root-cause-verified-2026-12-13)

Root cause confirmed: `runner-agent.py` claims via `/action do=claim`
(which sets `status=running` + `runner`) then `start_task`, but never
wrote `action.task_id`/`claim.session` — only the `started
devin-task-<tid> on <host>` comm. `_deliver_to_session` read only
`action.task_id` → every `/respond` and tony/ada `/comment` to a
runner-agent-claimed card returned "skipped (bad task_id)".
(kanban-dispatch's `start_pending` already stamps both fields — no
change needed there.)

### Fix half 1 — stamp at claim

- `board-api.py`: new `/action do=session {host, task_id}` verb
  (`do_session`). Board-owned field write gated to the claiming host
  (`canon_host` match on `action.runner`), requires
  `status=running`, validates `[A-Za-z0-9_-]{1,120}`, refuses a
  conflicting second tid, idempotent on re-post. Stamps
  `action.task_id` + `claim.session` in one write.
- `runner-agent.py` `claim_pass`: POSTs `do=session` right after
  `start_task` returns a non-empty `tid` (all dispatch lanes —
  devin/claude/kk_mac/opencode/nlm — return one; container/script
  return "" and skip). Best-effort: a failed POST logs and never
  fails the launched claim; safe against an un-deployed board-api
  (400 → warning only).

### Fix half 2 — comms fallback (shared resolver, no forked parsing)

- `dispatch_repos.py`: new canonical session-resolution section —
  `TASK_ID_RE`, `STARTED_TASK_ID_RE` (launch-marker variant),
  `claim_session`, `comms_task_id(card, launched_only=False)` (same
  newest-mention + prefix-extension logic merge-sweep had),
  `runner_task_ids(host, self_host)` (local read or ssh cat
  state.json; host validated before it becomes an ssh argv element),
  and `session_task_id(card, runner, self_host, accept, launched_only)`
  implementing merge-sweep's exact leg order with lazy ssh.
- `merge-sweep.py`: `task_id_for`, `_comms_task_id`,
  `runner_task_ids`, `TASK_ID_RE` now delegate to dispatch_repos —
  zero behavior change (parity-tested).
- `board-api.py` `_deliver_to_session`: when `action.task_id` is
  absent/invalid, resolves via `dr.session_task_id` with
  `accept=` the delivery charset gate (a corrupt task_id can't shadow
  a valid later leg) and `launched_only=True` (only 'started
  devin-task-<id>' launch lines count — a comment quoting a foreign
  or dead-attempt tid can't reroute the answer into that taskdir).
  `queue_delivery`'s snapshot now carries `claim` + `comms` so the
  off-lock worker can resolve.
- Same fallback applied to `_hide_dispatch_session_now` (identical
  gap: runner-agent sessions were never hidden on close) — plus the
  same charset gate that keeps a corrupt tid out of the transcript
  path / ssh unit name.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`
  (new cases: claim.session leg, corrupt-task_id skip, comms launch
  leg, non-launch-mention guard, do=session contract, queue_delivery
  snapshot fallback).
- merge-sweep delegation parity-tested via importlib harness
  (task_id → claim.session → comms → state.json order, prefix
  extension, scalar tolerance, hostile-runner ssh guard).
- LIVE on con01 against this very card (running dispatch, no
  task_id): `dr.session_task_id` resolved
  `20261213-173808-root-cause-verified-2026-12-13` via the comms
  'started' leg; `_deliver_to_session` returned "comment delivered to
  running session …" and the JSON line landed in
  `$TASK_DIR/answers.jsonl`. With the started line stripped, the
  state.json leg resolved the same tid.

## Not done / notes

- Deploy is out of scope (worktree-only dispatch): board-api on
  idc03 and runner-agents fleet-wide pick this up on the normal
  promote/sync path. Until board-api deploys, `do=session` POSTs
  400 harmlessly and the old skip behavior persists; the comms
  fallback heals delivery for cards claimed before the stamp exists.
- `render-board.py` keeps its own `_task_id_for` copy (standalone
  script, no board-module imports) — comment updated to name
  dispatch_repos as canonical.

lessons:
- runner-agent claims go through /action do=claim + start_task — task_id only exists AFTER launch, so stamping needs a second board-api verb (do=session), not a claim-body field.
- board-api queue_delivery snapshots must carry claim+comms or the off-lock worker can't run the fallback legs.
- merge-sweep's comms leg matches ANY devin-task- mention; session delivery needs the narrower 'started devin-task-' launch marker (launched_only) so quoted/dead tids can't reroute answers.
- _hide_dispatch_session_now had the same task_id-only gap — same root cause, fixed in the same pass.
