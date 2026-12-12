# NestTools mddb write-door verdicts — 2026-12-12

Card: `nesttools-door-mddb-writes` (ref SEC-1911), SEC-1901 follow-up.
Source finding: `docs/reports/nesttools-write-door-audit-2026-12-06.md`
— every agent-lane mddb write went direct to the mddb HTTP API with
the backend's key; per-bank `allowed_tools` ACLs, `instances_readonly`
mounts and confirm gates were in-lane only.

## Decision: option (a) — board-api `/memory` door

Implemented `POST /memory` on board-api (idc03:10000,
`REMOTE_WRITE_PATHS`) in this change:

- **Registry banks** (`bank=<slug>` or `collection=` reverse-resolved
  via `ssot.apps.ada-memory-banks.yml`): `writable=false` refused,
  `write_policy=confirmed` requires a `confirmed:true` assertion,
  and for `actor=ada` the `tool` field must be in the bank's
  `allowed_tools` — the in-lane ACL now has a server-side enforcement
  point. `{instance}` collections require an `instance` field.
- **Non-registry collections** governed by
  `docs/ssot/infrastructure/ssot.mddb-write-door.yml` `collections:`
  rules (`door: required|optional|none`, op + actor allowlists,
  per-collection mddb instance routing across leader :11023 / ops
  :11026 / ada_ops :11025 / cms :11027). Unlisted collections are
  refused — new collections must be declared before agents may write
  them.
- Ops: `put` → mddb `/v1/add` (upsert), `delete` → `/v1/delete`.
  Reads stay direct — the door governs mutations only.

Options (b) mddb-side collection policy and (c) blanket accepted-risk
were rejected: (b) is a bigger mddb change and duplicates policy the
banks registry already declares; (c) fails the card's done-condition
for the integrity-sensitive banks (personal memory, devin-handoff
ledger, lesson corpus).

## Per-row verdicts

| audit row | mddb target | verdict |
|---|---|---|
| `memory.remember` (`ada_remember`, guest `kind=guest`) | `ada-ha-bank-*` curated banks | **door-required** — route via `/memory bank=<slug>`; `allowed_tools` + `writable` enforced server-side. Guest-scope collection name is pinned in ada-voice, not this repo — add a `collections:` rule (or registry slug) at lane migration; until then guest writes stay on the in-lane ACL. |
| `memory.forget` (`ada_forget`) | same banks | **door-required** — `op=delete`, or `put` with `meta.status=retracted` where the lane wants an audit trail. |
| `memory.asset_save` | bank doc (`meta.image_url`) | **door-required** when it lands — the tool is staged (persona-photo-store), not deployed; migration note added to the policy file. |
| `agent.ops` | `ada-ha-events-<instance>` (+ local ops/meta) | **accepted-risk** — ops telemetry, low sensitivity, 30d retention; `door: optional` so the door accepts writes for audit but direct writes are tolerated. Local ops/meta half is unchanged accepted-risk. |
| `dev.dispatch` | `ada-ha-bank-devin-handoff` ledger + `devin-lesson-bank` | **door-required** — both collections are `door: required` in the policy file (handoff bank also registry-governed: `write_policy=confirmed`, `allowed_tools`). Spawn leg was already door-enforced via board-api `/card` (SEC-1914 correction); `followup`/`answer` residual stays accepted-risk behind the confirm gate. |
| `docs.archive` | `documents` collection | **door-enforced elsewhere** — bank is `writable=false` with `allowed_tools=[]`; doc-archive service (idc03:11025, X-API-Key) is the sole writer (SEC-1913 verdict stands). `/memory` refuses it — no second write path. |
| `comms.conv_journal` | CMS review surface (page/journal docs) | **door-required** — builds a CMS report page; `ada-cms-pages` is `writable=false`, so the write must terminate at a CMS door (`/report` or a declared `/memory` collection rule). Exact collection is pinned in ada-voice — flagged for the lane-migration card. |
| `sys.track_device` | `device-telemetry` (ops :11026) | **accepted-risk** — machine beacon telemetry (~300 docs/day/device, 7d retention), low sensitivity, high volume; `door: optional`. The `owner_only` tier stays in-lane (identity-contract gap, same as every door row). |
| `mcp.mddb` (devin provider) | ALL collections incl. deletes/admin | **door-required for mutations** — the provider's write tools must route through `/memory` for door-managed collections; destructive/admin surface (`delete_collection`, `delete_where`, automation/secret/webhook/scenario/skill mutations, `feature_set`, `bulk_ingest`, `fts_reindex`, backups) should be dropped from the devin allowlist — tracked under SEC-2125 (`nesttools-devin-mcp-tighten-allowlists`). Reads unaffected. |

## What this does NOT do (honest limits)

- **No lane migrated yet.** ada-voice, devin-dispatch scripts and the
  mcp.mddb allowlist live outside this repo/change — until lanes call
  `/memory`, direct mddb writes still work (mddb authenticates the API
  key, it has no per-write agent policy — option (b)'s gap). The door
  is the enforced path; key scoping/revocation is the follow-up that
  makes it exclusive.
- **Tier enforcement stays in-lane.** `confirmed:true` is an
  assertion, `from`/`tool` are self-asserted — identical to every
  other door until the signed actor envelope
  (`nesttools-lane-identity-contract`) lands.
- **Guest memory collection unnamed** — needs one line of ada-voice
  source to pin, then a `collections:` entry here.

## Follow-ups

- Lane migration card(s): ada-voice `ada_remember`/`ada_forget`/
  `asset_save`/`conv_journal`/`track_device`/`ops` → `/memory`;
  devin-dispatch ledger writers → `/memory`; mcp.mddb allowlist
  tightening (SEC-2125).
- After migration: scope mddb API keys per caller so door-managed
  collections refuse non-door writes at the mddb layer too.

## How to verify

- `python3 -m pytest tests/board/test_board_api_memory.py` — 17 tests:
  bank ACL, confirmed assertion, allowed_tools, instance expansion,
  reverse resolution, door required/optional/none/unlisted, routing.
- Smoke against real SSOT (upstream stubbed): `bank=devin-handoff` →
  leader :11023; `collection=documents` → refused (writable=false);
  `collection=device-telemetry` → ops :11026.
- Policy: `docs/ssot/infrastructure/ssot.mddb-write-door.yml`.
- Trail: `docs/ssot/jobs/security/2026-12-12-nesttools-door-mddb-writes.yml`.
