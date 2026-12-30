# MDDB embedding providers — OpenRouter primary, rollback to Gemini

Status: active since 2026-09-23. All collections embedded in the
OpenRouter/Vertex `gemini-embedding-2` space (768 dims).

## Why OpenRouter is primary

Google AI Studio free-tier quota for `gemini-embedding-2` flaps under
load (429s for hours). OpenRouter serves the same model via its
`Google` (Vertex) route at ~$0.20/M tokens — stable and cheap.

**Critical**: Vertex and AI Studio produce *different* vectors for the
same model name — Vertex applies `task_type` conditioning by default.
Vectors from the two endpoints are NOT interchangeable. The whole
corpus must stay on ONE path or scores collapse to ~0.

## Active configuration

- Proxy: `scripts/mddb/gemini-ollama-proxy.mjs` (deployed to
  `idc01:~/.config/containers/mddb/proxy/`, quadlet
  `systemd/gemini-ollama-proxy.container`).
- Env (`idc03:~/.config/secrets/mddb-gemini.env`):
  - `OPENROUTER_API_KEY` — enables the OR tier.
  - `OPENROUTER_PRIMARY` — `1` = OR serves every request (Gemini/Ollama
    degraded fallbacks only); `0` = free-Gemini first, OR during outage
    (current: `0`).
  - `OR_FALLBACK_DAILY_CAP` — max billed OR batches per UTC day
    (current `5000`), then OR is skipped like an open circuit.
  - `PAID_GEMINI_HOURLY_CAP` / `PAID_GEMINI_DAILY_CAP` (added
    2026-11-17, card idc03-gemini-ollama-proxy-paid-fallback) — max
    billed calls on the `GEMINI_API_KEY_PAID` leg per UTC hour/day
    (current `150`/`2000` ≈ ≤$0.20/day). Beyond it the paid leg refuses
    before any API call and embeds hard-fail (mddb marks the doc's
    embedding failed — retryable on recovery) instead of draining the
    key. Counters reset on window roll or proxy restart; live values in
    `/health` (`paid_calls_hour`/`paid_calls_today`).
  - Free-lane budget (added 2026-11-18, card
    embed-free-lane-daily-budget; all OFF by default):
    - `FREE_GEMINI_HOURLY_BUDGET` — max free-leg calls per UTC hour
      across ALL requests. Paces the daily free quota across 24h so a
      bulk burst can't drain it by morning; past it the free leg
      refuses and the backup chain serves until the hour rolls.
    - `FREE_GEMINI_BULK_DAILY_BUDGET` — max free-leg calls per UTC day
      for bulk-marked requests. Marking: `x-embed-lane: bulk` request
      header or `"lane":"bulk"` in the request body; embed-pool-shim
      stamps it via `EMBED_POOL_LANE=bulk`. mddbd sends no marker —
      its index churn shares the unmarked lane with queries.
    - `PAID_GEMINI_BULK_ALLOW=0` — bulk-marked requests also skip the
      paid leg, preserving the capped trickle for interactive traffic.
    - A budget refusal throws a tagged `freeBudget` error: the request
      routes to the backup chain WITHOUT tripping the provider circuit
      or paging `embed_circuit_open` (pacing is policy, not a provider
      failure). Trips emit the `embed_free_budget` ops-event (damped
      15min); live counters in `/health` (`free_calls_hour`,
      `free_calls_today`, `free_bulk_calls_today`).
- Provider pin: `provider.order: ["Google"], allow_fallbacks: false` —
  OR's default `Google AI Studio` upstream is broken
  (`API_KEY_INVALID`) and is a different vector space anyway.
- Fallback chain (free-first mode): free Gemini → OR → paid Gemini
  (`GEMINI_API_KEY_PAID`, capped) → hard-fail. Ollama `nomic-embed-text`
  is NEVER a substitute — different vector space, wrong-space writes
  poison the index and wrong-space queries return garbage scores.
  Degrading to local ollama for these collections is therefore a
  deliberate non-option; bounded-fail is the designed degrade.
- Response `fallback` field reports which provider served each request
  (`google/gemini-embedding-2` = OR, `nomic-embed-text` = Ollama).
- Ops paging (2026-11-12, card mddb-circuit-open-page): the proxy emits
  ops-event docs into `ada-ha-events-tony` at failure time —
  `embed_circuit_open` when a provider circuit trips closed→open,
  `embed_providers_down` after `EMBED_FAIL_ALERT_AFTER` (3) consecutive
  failed embed requests, `embed_provider_restored` on recovery, and
  `embed_paid_cap` (2026-11-17) when a paid-fallback cap starts
  refusing. Emits
  are fire-and-forget POSTs to `MDDB_OPS_URL` (default
  `http://100.102.134.91:11023`), rate-limited `OPS_ALERT_MIN_MS`
  (15min) per type, and `/health` exposes `embed.consecutive_failures`
  / `failures_total` / `last_error` so mddb-embed-probe corroborates.
  Deploy = copy the .mjs into `~/.config/containers/mddb/proxy/` +
  `systemctl --user restart gemini-ollama-proxy`.

## Rollback to direct Gemini (kept for later)

1. Remove `OPENROUTER_PRIMARY=1` from `mddb-gemini.env` (keep the key —
   OR stays as the middle fallback tier).
2. `ssh idc03 'systemctl --user restart gemini-ollama-proxy'`
3. **Mandatory full reindex** — the corpus is in Vertex space and
   direct-Gemini queries will not match it:
   ```bash
   # for each collection in /v1/stats:
   curl -X POST http://100.102.134.91:11023/v1/vector-reindex \
     -H 'Content-Type: application/json' \
     -d '{"collection":"<name>","force":true}'
   ```
   Run it as a background loop — big collections take minutes and the
   endpoint may return an empty body while completing server-side.
4. Verify: `ADA_MEMORY_BANKS_FILE=... python3 scripts/ada/recall-canary.py`
   should pass ~10/12+.

## Known issues

- MDDB `HNSW Add recovered from panic` (nil vector) still drops
  occasional chunks during bulk reindex — a doc may lose tail chunks
  (seen on `tony-projects/public-host-plan`, `kb-development`).
  Affected docs need re-add or split ingest; fix is upstream in mddb.
- OR key spend limit — check `GET /api/v1/auth/key`
  (`limit_remaining`); topped to $4 on 2026-09-23.
- OR-primary mode is FAIL-HARD: if OR errors the proxy returns 502 —
  Gemini/Ollama are never used because a wrong-space write is worse
  than an error. Response field `provider` names the serving backend.
- `mddb-embed-space-check.timer` (hourly flip back to Gemini space)
  RETIRED 2026-09-23 — obsolete and dangerous under OR-primary: on
  Gemini recovery it would have reindexed the corpus into a second
  space. Unit files + script removed from idc01.
- Incident 2026-09-23: Cloudflare WARP (`warp-svc`) running on idc01
  mangled inbound connections — SSH dropped pre-banner, services hung.
  Root cause not fully isolated (its fwmark/table-65743 rules coexist
  with tailscale's without an obvious main-table clash — likely a
  userspace interception or resource issue). ARCHIVED: unit stopped +
  disabled 2026-09-23; re-enable only after investigating why it was
  installed (Cloudflare Zero Trust for the future domain?). If SSH to
  idc01 ever accepts TCP then closes before the banner, check
  `systemctl is-active warp-svc` first.

## Verification commands

```bash
# which provider serves embeds:
ssh idc01 'curl -s http://127.0.0.1:11435/api/embed \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"gemini-embedding-2\",\"input\":\"probe\"}"' | jq .fallback
# → "google/gemini-embedding-2" means OR (correct steady state)

# proxy log:
ssh idc01 'podman logs --tail 20 gemini-ollama-proxy'

# recall benchmark:
ADA_MEMORY_BANKS_FILE=~/.config/ada/memory-banks.json \
  python3 scripts/ada/recall-canary.py
```

## Stored embedding configs override env (learned 2026-11-24, :11023 bge migration)

mddb persists named embedding configs in the DB
(`GET /v1/embedding-configs`) and a stored `isDefault` config **wins
over `MDDB_EMBEDDING_*` env** for the embed worker — env only applies
when no stored default exists (mddb-cms :11027 has `configs:null`,
which is why its env-only migration worked; :11023 had a staged
`gemini-proxy` default that silently kept serving embeds after the env
swap). Boot log `"vector search enabled" source="stored config"` is
the tell; `/v1/config` `vectorConfig.source` shows which layer reports.

Switching planes on an instance WITH stored configs:

```bash
# 1. env swap in the quadlet (apiUrl/model/dimensions) + daemon-reload
# 2. create/fix the stored config, then flip default:
curl -X POST $MDDB/v1/embedding-configs/set-default \
  -H 'Content-Type: application/json' -d '{"id":"bge-m3-local"}'
# apiUrl pointing at a private IP is SSRF-blocked on write — the host
# must be in MDDB_OUTBOUND_ALLOWLIST (env, needs restart) or use
# loopback. embed-pool-shim binds the tailnet addr only, so 127.0.0.1
# does NOT reach it.
curl -X PUT $MDDB/v1/embedding-configs/bge-m3-local \
  -H 'Content-Type: application/json' -d '{"name":"...","provider":"ollama",
  "model":"bge-m3","dimensions":1024,"apiKey":"","apiUrl":"http://<ip>:11436",
  "isDefault":true}'   # PUT needs the FULL object
# 3. restart mddb.service — the embed worker caches the config
# 4. force reindex per collection (content-hash skip means force:true)
```

Rollback = `set-default` back to `gemini-proxy` + restart + reindex.
Config list on :11023 post-migration: `bge-m3-local` (default,
http://100.102.134.91:11436), `gemini-proxy` (:11435 fallback),
`nomic-local` (:11434 staged). Full runbook:
`docs/ssot/jobs/mddb/2026-11-24-leader-11023-bge-m3-migration.yml`.

## Autodetect can re-enable embedding on "no embedding" instances (2026-12-30)

mddb probes `localhost:11434` at boot when no provider is configured
and self-enables vector search (`source=autodetected` in `/v1/config`
`vectorConfig`, boot log `"vector search enabled" ... url=http://
localhost:11434`, model picked from whatever ollama has loaded). Env
absence does NOT mean embedding is off — same lesson as stored configs,
one layer down. On 2026-12-29 22:30 this fired on **mddb-ops :11026**
(declared no-embedding): the host-logs embed backlog then drained
~1 embed/s into idc03's local llama-server (~134% CPU on 4 cores) —
a top driver of the host saturation wedge
(card `idc03-host-cpu-saturation-wedge-residual`). Fix shipped:
`Environment=MDDB_EMBEDDING_AUTODETECT=0` in
`stacks/idc03/mddb-ops/mddb-ops.container` + restart; verified
`vectorConfig: null` and zero `/api/embed` traffic to :11434.

Rule: any mddb instance that must NOT embed needs BOTH no stored
default config AND `MDDB_EMBEDDING_AUTODETECT=0` — check
`GET /v1/config .vectorConfig.source` (`autodetected` / `stored
config` / `environment`) after every boot that follows an ollama
restart, since the probe only succeeds while :11434 answers.
