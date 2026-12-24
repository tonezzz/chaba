# Dispatch outcome — blocked-by-dangling-ref-starves-forever (KNB-2104)

## What was wrong

`runner-agent.py claim_pass` resolved `blocked_by` via
`by_id.get(card["blocked_by"]) or {}` where `by_id` covers live
`cards/*.yml` only. A blocker that no longer exists (deleted,
archive-GC'd, or free text) produced `{}`, and
`blocker_released({})` returned False — a bare `continue` with zero
comms every pass, forever. This is exactly what starved
tei-cuda-leg-vram-budget + llm-speculative-decode-bench ~30h on
2026-12-08. Root cause was a divergence: `kanban-dispatch.py
_blocker_released` has always treated a missing blocker file as
released; the runner-agent version (added in f1b2c404383) had no
missing-card case.

## What changed (commit 34f96ee3704 on dispatch/20261208-202403-…)

- `scripts/board/runner-agent.py`
  - `blocker_released({})` → True — a dangling `blocked_by` releases
    the gate, matching kanban-dispatch semantics.
  - `claim_pass` posts a rate-limited `note_defer` (kind `blocked-by`,
    new `verb="notes"` param so the comms reads "host notes:" not
    "host defers:") whenever the gate releases on a missing blocker —
    auditable, debounced per GPU_DEFER_SECS like every other gate note.
  - `blocked_by` lookups now `str().strip()` in claim_pass AND
    verdict_pass — a list/malformed value previously raised
    `TypeError: unhashable type` inside `by_id.get()` and killed the
    whole claim pass.
- `scripts/board/board-invariants.py` — new **D1 dangling-blocked-by**
  rule: live backlog/doing cards whose `blocked_by` resolves to no
  card in `cards/` or `cards/archive/` (stem + id + ref, mirroring
  board-api `card_path`). Whole-board index builds lazily only when a
  card carries `blocked_by`; alert slug `invariant-dangling-blocked-by`.
- `scripts/board/board-api.py` — `do_create` warns (never blocks) via
  new `blocked_by_warn()` when `blocked_by` resolves to nothing —
  comms note + response-message suffix.
- `scripts/devin/runner-tooling.manifest.json` — runner_agent pin
  bumped (contract requires same-commit).
- `docs/ssot/kanban/ssot.kanban.yml` — `blocked_by` field doc now
  states the release semantics + free-text role.
- `docs/ssot/jobs/kanban/2026-12-08-blocked-by-dangling-ref-release.yml`
  — full decision/runbook trail.
- `tests/board/test_blocked_by_dangling.py` — 9 new tests.

## Audit result (item 3)

One-off scan resolving every `blocked_by` against live + archive
(4,914 resolvable names):

- **LIVE cards with dangling blocked_by: 0** — board is clean; both
  incident cards had the field removed by hand ~20:10.
- **ARCHIVED: 6** (all column=done, historical/harmless):
  `barrier-image-copy` ("tony"), `sunsynk-bat34` ("tony"),
  `tony-omen-post-reboot-2026-11-06` ("Tony approval…"),
  `qwen3-coder-30b-omen-benchmark` (free-text note),
  `board-api-write-latency-60s…939aed` (stringified-list quoting
  artifact), `provision-tony-dev-8127…1b5b1c` (ref to since-GC'd
  `ha-staging-actuation-guard`).

Notable semantic: free-text `blocked_by` (e.g. "tony") never gated
claims on the kanban-dispatch path and now releases on
runner-agent too — it feeds kanban-brief's `blocked:tony` urgency
surface and the board badge only. D1 flags it as dead config so
authors fix or drop it.

## Verification

- `pytest tests/board/test_blocked_by_dangling.py` — 9/9 pass.
- Regression: claim_order + defer_spam + runner_agent_gate/retry/lane
  + queue_starvation + board_invariants = 113 pass;
  board-api suites (mutations/main/reads/action-persistence/liveness/
  jobs-evidence/wp-comment) = 122 pass; `board-api.py --selftest` ok;
  `board-invariants.py` live run all-ok incl. `D1: 0`;
  runner_tooling_contract + runner_self_update = 21 pass.

## How to verify after merge

1. On a runner host, `sha256sum scripts/board/runner-agent.py` should
   match the manifest pin `fe2abf2b…`; sync-runner-tools /
   `_self_update` propagates it (never-downgrade rule applies).
2. Create or edit a card with `blocked_by: <nonexistent-id>` and
   queue it — next claim pass should claim it and leave one
   `<host> notes: blocked_by <id> resolves to no card on the board —
   releasing the gate` comm.
3. `python3 scripts/board/board-invariants.py` prints `[ok] D1: 0`
   (or lists offenders); `--alert` writes
   `invariant-dangling-blocked-by.yml` when non-empty.
4. `POST /card {"id": "x", "blocked_by": "ghost"}` returns a message
   containing the WARNING and the card comms carry it.

lessons:
- runner-agent and kanban-dispatch implement the SAME claim gates twice — a semantics fix in one silently diverges from the other; when touching claim gates, check both files.
- runner-tooling.manifest.json pins runner-agent.py by sha256 — any edit needs a same-commit pin bump or test_runner_tooling_contract fails.
- /cards (load_cards) covers cards/*.yml only; archived cards resolve via board-api's _archive_index — "missing from /cards" ≠ "missing from the board".
- note_defer debounces on _defer_norm(reason) which strips digits — two different dangling blocker ids on one card share a debounce slot for GPU_DEFER_SECS.
