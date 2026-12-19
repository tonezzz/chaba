# Dispatch outcome — mddb-embed-throughput-idc03-spec-gap (remainder)

## What was done

Delivered the two uncovered spec items from parent card
`mddb-embed-throughput-idc03` (commit `43dcbec4afa` on dispatch branch):

1. **Spec item (3) — decision recorded.** Source-level review of the
   deployed fork branch `embed-storm-resilience @7014ae66` (image
   `localhost/mddb:2.19.14-embedstorm`) plus live idc03 evidence,
   written to
   `docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml`.
   Decision: **bounded write admission → 503 + Retry-After** is the
   primary fix (new fork code — no env-only path exists without auth);
   **durable embed queue deprioritized** (park-instead-of-drop already
   prevents silent loss, and the new `mddb-cms-vector-reindex` job is
   the daily durability backstop); **vector checkpoint coverage is
   config-only** via per-collection `quantization` (PUT
   /v1/collection-config — no image rebuild). Scope posted to MEM-2768
   (`mddb-fork-cms-write-path-backpressure`).

2. **Live verification attempted — verify bar still failing.** The
   service is actively wedging: watchdog auto-restarts at 00:02 and
   00:23 ICT (2 of 6/day budget in <1h), 75 `/v1/add` write-timeout
   warnings in the 13min after the second restart (elapsed 2m14s–3m05s
   vs 120s `MDDB_HTTP_WRITE_TIMEOUT`), embed queue depth ~1, load ~8,
   mddbd ~177% CPU. Board request `verify-bar-p95-5s-queue-100-zero-
   watchdo-b616cf` raised on the spec-gap card asking Tony to pick the
   unblock path (recommended: MEM-2768 dispatch on tony-dell AND
   idc03 capacity relief in parallel).

## Key findings (new this dispatch)

- Every `/v1/add` is ONE bbolt write tx (doc + bykey + metaIndex +
  revision + FTS) serialized on the single DB writer; embed enqueue is
  post-tx. There is **no admission control** on the path —
  `guardWrite → writeBlocked()` only covers freelist-rebuild and
  cluster-leadership.
- GO-054 tenant limits (`MDDB_TENANT_MAX_CONCURRENT_WRITES`,
  `MDDB_TENANT_WRITE_RPS`) exist but require auth claims —
  `admitRequest()` no-ops with `MDDB_AUTH_ENABLED=false` (fleet-wide).
- `MDDB_RATE_LIMIT_*` is a per-IP request-*rate* limiter — cannot bound
  in-flight handlers; rejected as the fix.
- Embed queue is healthy during wedges (depth ~1) — the wedge is
  bbolt-writer CPU starvation, not embed backlog.
- `quantization` (int8/int4, `diskOnlyVectors`) is a runtime
  per-collection config — checkpoint-persist rollout needs no fork
  image rebuild.

## How to verify

- `git show 43dcbec4afa` — trail doc
  `docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml`.
- Card comms: decision posted on `mddb-fork-cms-write-path-backpressure`;
  status + request on `mddb-embed-throughput-idc03-spec-gap`.
- Live: `curl http://100.102.134.91:11027/v1/vector-stats` (queue),
  wedge timeline on card `mddb-cms-wedge-alert`.

spec_coverage:
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: done
    note: "Considered with source-level evidence; decision recorded in docs/ssot/jobs/mddb/2026-12-20-mddb-cms-write-backpressure-decision.yml — write-admission 503 backpressure is the fix (MEM-2768), durable embed queue deprioritized (reindex job is the backstop), checkpoints via config-only quantization. Spec verb is 'consider'; implementation tracked on MEM-2768."
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "Still wedging at 00:40 ICT: watchdog auto-restarts 00:02 + 00:23, 75 /v1/add write-timeouts post-restart, load ~8, mddbd 177% CPU. Requires MEM-2768 deployed + idc03 capacity relief; board request raised for the unblock path."

lessons:
  - mddb fork already ships GO-054 per-tenant write limits and a GO-043 in-tx quota gate, but tenant limits no-op without auth claims — check MDDB_AUTH_ENABLED before assuming env knobs apply.
  - MDDB_HTTP_WRITE_TIMEOUT bounds only the response write; "handler finished after the HTTP write timeout" means the bbolt tx completed anyway — handler pileup queues on the single DB writer lock, unbounded.
  - Embed queue depth is NOT a write-latency signal: enqueue is post-commit, so /v1/add stalls show queue~0 while writes time out — check iostat/load/mddbd CPU before blaming embeddings.
  - Per-collection quantization (int8/int4 + diskOnlyVectors) is runtime config via PUT /v1/collection-config — vector-checkpoint rollout needs no image rebuild, only reindex + recall check.
  - mddb-cms-wedge-alert card comms (/card/mddb-cms-wedge-alert on board-api) are the fastest wedge/restart timeline — no ssh needed for episode forensics.
