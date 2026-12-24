# Dispatch outcome — nesttools-door-mddb-writes (SEC-1911)

## What changed

Picked option (a) from the card spec — implemented the board-api
`/memory` write door plus a per-collection verdict policy, and scored
every mddb-mutating audit row.

- `scripts/board/board-api.py` — `POST /memory` added to
  `REMOTE_WRITE_PATHS`; `do_memory()` enforces policy server-side:
  - `bank=<slug>` (or `collection=` reverse-resolved via
    `ssot.apps.ada-memory-banks.yml`): `writable=false` refused,
    `write_policy=confirmed` requires `confirmed:true`, `actor=ada`
    must pass `tool` ∈ `allowed_tools`, `{instance}` collections
    require `instance`.
  - Non-registry collections governed by
    `docs/ssot/infrastructure/ssot.mddb-write-door.yml`
    (`door: required|optional|none`, op/actor allowlists); unlisted
    collections refused (fail-closed).
  - Routing across the four mddb instances (leader :11023, ops :11026,
    ada_ops :11025, cms :11027) declared in the policy file — callers
    never pick a URL. `put`→`/v1/add`, `delete`→`/v1/delete`.
- `docs/ssot/infrastructure/ssot.mddb-write-door.yml` — new policy SSOT.
- `docs/reports/nesttools-door-mddb-writes-verdicts-2026-12-12.md` —
  per-row verdicts; `docs/ssot/jobs/security/2026-12-12-nesttools-door-mddb-writes.yml` — trail.
- `docs/ssot/infrastructure/ssot.tools.yml` — SEC-1911 verdict notes on
  all nine mddb-mutating rows.
- `tests/board/test_board_api_memory.py` — 17 tests, all pass.
- Follow-up card filed: **SEC-2236** (lane migration to /memory +
  mcp.mddb allowlist tightening; pairs with SEC-2125).

## Verdicts (summary)

- **door-required**: memory.remember/forget, memory.asset_save,
  dev.dispatch ledger (devin-handoff + devin-lesson-bank),
  comms.conv_journal, mcp.mddb mutations.
- **accepted-risk**: agent.ops events, sys.track_device telemetry
  (machine telemetry, `door: optional`).
- **door-enforced elsewhere**: docs.archive (doc-archive sole writer;
  `documents`/`ada-cms-pages` banks are `writable=false` so /memory
  refuses them — no second write path).

## Honest limits

Lanes have not migrated (ada-voice/devin-dispatch/mcp.mddb live outside
this repo) — direct mddb writes still work until callers move to
/memory and keys get scoped. `confirmed`/`tool`/`from` are assertions,
same two-layer split as every other door until the signed actor
envelope. Guest memory collection name is pinned in ada-voice — one
`collections:` entry needed at migration.

## How to verify

- `python3 -m pytest tests/board/test_board_api_memory.py` → 17 passed.
- Smoke (upstream stubbed): `bank=devin-handoff`→leader :11023;
  `collection=documents`→refused writable=false;
  `collection=device-telemetry`→ops :11026.
- Commit `21e1aa73a00` on `dispatch/20261212-210719-finding-from-docs-reports-nest`.
- Note: `board-api.py --selftest` fails at HEAD too (pre-existing,
  unrelated — answer-sweep queue assertion).

lessons:
- board-api `notes:` fields in ssot.tools.yml are plain scalars in some rows — a ": " inside appended text breaks YAML; use "—" or `>-`.
- MDDB is four instances (leader :11023 / ops :11026 / ada_ops :11025 / cms :11027), not one — any generic mddb door needs declared collection→instance routing.
- The banks: registry in ssot.apps.ada-memory-banks.yml already carries writable/write_policy/allowed_tools — reuse it as the server-side ACL instead of duplicating policy.
- evals/opencode-lane/out/ is gitignored — lane-envelope artifact paths are runner-writable, not committable deliverables.
- Careful with hand-typed worktree paths in dispatch sessions — a one-digit typo (20261012 vs 20261212) created a stray directory tree outside the worktree.
