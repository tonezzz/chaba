# MDDB ops split — migration plan

> **Current state (2026-12-13)** — the plan below is the original
> design; the as-built system has since grown to **five planes**.
> Do not read the topology/collection tables below as current —
> they predate the content-plane split (MEM-0545) and the logs plane.
>
> | port | host | plane | collections |
> |---|---|---|---|
> | 11023 | idc03 (100.102.134.91) | memory/primary | `ada-ha-bank-*`, `devin-lesson-bank`, misc small |
> | 11025 | idc02 (100.123.163.11) | ops | `ada-ha-events-*`, `ada-ha-actions-*`, `ada-ha-snapshots-*`, `ada-ha-recall-summary-*`, `ada-ha-scenario-reports`, `yomi-digest` |
> | 11026 | idc03 | logs | `host-logs`, `device-telemetry`, `host-logs-state`, `ops-digests` |
> | 11027 | idc03 | content/CMS | `ada-cms-*`, `chaba-*`, `kb-*`, `documents`, `infrastructure-ssot`, `chaba-lessons` |
> | 11028 | ~~idc02~~ RETIRED 2026-12-20 | embed replica | plane retired (card mddb-embed-11028-retire-execution) — prod :11023 already serves bge-m3 dense via embed-pool-shim :11436; cold DB copy `idc02:~/backups/mddb-embed-11028-retired-20261220/` kept to ~2026-12-27 |
>
> Routing is per-collection: ada-voice `backend/mddb_planes.py`
> (`plane_base_for`), chaba scripts use `MDDB_OPS_URL`/`MDDB_CMS_URL`/
> `MDDB_LOGS_URL` envs with canonical-plane defaults. The mddb MCP on
> `:9000` fronts :11023 only (MEM-2249 boundary decision). Historical
> note: all pre-split residue collections were migrated off :11023 and
> deleted 2026-12-13 (`scripts/ops/mddb-plane-residue-cleanup.py`);
> `scripts/audit/mddb-plane-guard.py` keeps new stragglers out.

Goal: move high-volume append-only telemetry off the authoritative
leader (idc01) so the semantic index stays small and fast. Vector
index cold start is currently ~2h on 21k docs; ~80% of that is
telemetry that never needs embeddings.

## Target topology

```
idc01  mddb leader :11023 (wr)          — banks, CMS, SSOT, KB, reports
       semantic embeddings ON (ollama gemini-embedding-2)
       ~4k docs — index load minutes, not hours

idc02  mddb-ops    :11025 (wr)          — telemetry, append-only
       embeddings OFF entirely (no provider env)
       expendable — rebuildable from writers, no backup SLA

idc02  mddb-lab    :11024 (ro snapshot) — nightly file-copy of leader

tony-dell          follower (ro)        — geo DR of leader only
```

## Collection assignment

**Move to mddb-ops** (~17.2k docs — 80% of today's index):

| collection | docs | writers |
|---|---|---|
| host-logs | 11,110 | log-shipper.py |
| ada-ha-events-* | 3,667 | event_recorder, realtime_provider |
| ada-ha-scenario-reports | 940 | scenario-report/benchmark/prune |
| ada-ha-snapshots-* | 540 | tool_runner (cam/action snaps) |
| ada-ha-recall-summary-* | 266 | conversation_memory, summary_rollups |
| ada-ha-actions-* | 166 | tool_runner action log |
| yomi-digest | 487 | digest-to-mddb.mjs |

**Keep on leader** (~4.1k docs — semantic content):

> Superseded 2026-12: everything in this list except the memory banks
> later moved to the :11027 content plane — see the current-state
> table at the top of this doc.

- `ada-ha-bank-*` (all memory banks — tony, kk, handoff, general, …)
- `ada-cms-pages`, `ada-cms-automation`
- `ada-ha-reports-*`, `ada-ha-device-safety/confidence-*`
- `infrastructure-ssot`, `kb-*`, `chaba-docs`, `chaba-archive`,
  `chaba-architecture`, `devin-kb`

Scenario reports ride with ops — they're run output, not user memory.
(If we want them searchable by meaning later, promote to leader.)

## Code changes

**ada-voice `backend/mddb_client.py`** — add a second client:

```python
MDDB_OPS_URL = os.environ.get("MDDB_OPS_URL") or MDDB_BASE_URL

OPS_COLLECTIONS = (
    "host-logs", "ada-ha-events-", "ada-ha-actions-",
    "ada-ha-snapshots-", "ada-ha-recall-summary-",
    "ada-ha-scenario-reports", "yomi-digest",
)

def for_collection(name: str) -> MddbClient:
    """Route by collection prefix — ops streams go to mddb-ops,
    everything else to the leader. Prefix match, not exact, so
    per-instance names (ada-ha-events-tony) just work."""
    if any(name.startswith(p) for p in OPS_COLLECTIONS):
        return ops_client()
    return default_client()
```

Every write site swaps `mddb()` for `for_collection(name)` — the
routing lives in one place; writers keep their collection names.

**Writer sites to touch** (each is a 1-line client swap):

- `backend/event_recorder.py` — `ada-ha-events-{instance}`
- `backend/realtime_provider.py` — `_ops_collection` writes
- `backend/tool_runner.py` — snapshots + actions collections
- `backend/conversation_memory.py` — recall-summary writes
- `backend/summary_rollups.py` — recall-summary rollups
- `chaba/scripts/ada/log-shipper.py` — host-logs (`MDDB_OPS_URL` env)
- `chaba/scripts/ada/ops-report.py` — reads host-logs for reports
- `scripts/digest-to-mddb.mjs` — yomi-digest
- `scripts/scenario-*.py` — scenario reports

**Reads that cross the boundary**: `ops-report.py` and any Ada tool
that reads events/actions (recall paths) must query `ops_client` for
ops collections. `for_collection` handles this symmetrically.

## mddb-ops instance (idc02)

Quadlet `mddb-ops.container`, port **11025** tailnet-only:

```
MDDB_MODE=wr
MDDB_REPLICATION_ROLE=standalone
# NO MDDB_EMBEDDING_* — provider unset means no vector index at all
MDDB_DATA_DIR=/var/lib/mddb-ops
```

No embedding provider → no index load → cold start in seconds.
Retention: TTL or a nightly prune job (host-logs older than 30d are
dead weight — pick the policy when we see growth).

## Migration steps

1. **Stand up mddb-ops** on idc02 (quadlet, no embeddings, tailnet :11025)
2. **Ship the client change** to ada-voice staging on idc02 — run
   `camera_describe` + a scenario against ada-lab; verify ops writes
   land on 11025 and bank reads still hit the leader
3. **Set `MDDB_OPS_URL=http://100.123.163.11:11025/v1`** in ada-ha env
   on idc01; redeploy via deploy-ada.sh
4. **Verify split**: writes to `ada-ha-events-tony` appear on idc02,
   `ada-ha-bank-*` on idc01; CMS unaffected
5. **Historical data** — leave existing ops collections on the leader
   initially (read-only residue). Optional: bulk-copy to ops then
   delete from leader in a separate step *after* writers are confirmed
   repointed — never delete first
6. **Vector index benefit**: once the leader's ops collections are
   deleted and it restarts, index load drops from ~2h to minutes
   (~4k semantic docs)

## Rollback

Unset `MDDB_OPS_URL` → every client falls back to the leader. No data
loss either direction; ops collections on idc02 are re-pullable from
the writers' sources (logs, events regenerate).

## What this buys

- idc01 index: 21k docs → ~4k, cold start ~2h → minutes
- Restart/reindex no longer a weekly outage risk
- mddb-ops can be wiped/rebuilt freely — telemetry, not memory
- Clear growth story: banks/CMS scale on the leader, telemetry scales
  on the expendable node

## Explicit non-goals

- idc01 stays leader — idc02 is lab + expendable ops, never authoritative
- No live replication between leader and ops (the OOM lesson)
- tony-dell follows only the leader — it doesn't need telemetry

## Chaba-side repoint (2026-11-16, card ops-event-plane-split-brain-fix)

Ada-voice had been routing all ops collections to :11025 since
2026-10-23, but chaba-side scripts still used `MDDB_BASE_URL` :11023 —
ops-event docs landed on both planes and each side's readers saw a
subset. Repointed every repo surface touching ops collections:

- ops-collection-only scripts now read `MDDB_OPS_URL` (default
  `http://100.123.163.11:11025/v1`) — no `MDDB_BASE_URL` fallback, so a
  leader pin can't silently pull ops traffic back.
- mixed scripts keep the leader for banks/vector-search and emit/read
  ops collections on `MDDB_OPS` (embed-probe, memory-standard,
  vector-reindex, recall-canary, render-report-feed).
- collection-routing dispatchers (`_base()` in kanban-act,
  report-ada-debug) gained an `_OPS_COLS` prefix rule.
- note there are TWO ops-ish instances: idc02 :11025 (ada-ha-*
  telemetry, `MDDB_OPS_URL`) and idc03 :11026 (host-logs — some tools
  unfortunately reuse `MDDB_OPS_URL` for it; prune-old-docs uses
  `MDDB_ADA_OPS_URL` for the ada plane to avoid the collision).
- job envs pin `MDDB_OPS_URL` + `MDDB_BASE_URL`->ops transitionally so
  pre-repoint builds on unsynced checkouts land on the right plane
  (house-timeline precedent).

Open: post-split chaba-side ops-event docs that landed on the leader
between 2026-10-23 and this repoint exist only there — copying them to
:11025 (and later deleting leader residue) is a board request on the
card, pending Tony.

## Read replica split (2026-10-06, ada-voice `backend/mddb_client.py`)

A third routing layer for the idc01 read-only follower (`mode:"read"`,
binds `100.74.146.0:11123`, gRPC replication from leader `:11024`):

- `MDDB_READ_URL` — follower base URL; unset = all reads on leader
- `MDDB_READ_MODE` = `prefer` (default): follower-first, lag-gated —
  for batch/remote consumers offloading the leader
- `MDDB_READ_MODE` = `fallback`: leader-first, follower only on
  transport/5xx failure — for services co-located with the leader
  (leader-down recall resilience without replica latency on the
  happy path)
- `MDDB_READ_MAX_LAG_MS` (default 120000) — follower is only used while
  `healthy:true` and `replication_lag_ms` under this; checked against
  `/v1/replication/status`, cached 30s, fails closed to leader

Invariants: writes AND `update_document`'s merge-read always hit the
leader (`prefer_leader=True`) — a stale replica would merge-then-write
missing fresh edits. Ops collections never route to the follower.

Caution: follower can run hours behind (post-snapshot catch-up, bulk
reindex) — never set `MDDB_READ_URL` without the lag gate doing its
job; `healthy:false` in `/v1/replication/status` means replicate is
broken or catching up.
