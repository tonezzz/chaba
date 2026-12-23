# Dispatch outcome — mddb-embed-storm-resilience-jobruns-breaker (MEM-1708)

## What changed

**mddb-fork** (`~/CascadeProjects/mddb-fork`, branch `embed-storm-resilience` @7014ae66, pushed to tonezzz/mddb fork; base persist-quantized @906cea45):
- `MDDB_EMBEDDING_SKIP_COLLECTIONS` env (comma list, trailing `*` = prefix): matching collections' docs are written with NO embedding job, gated once in `firePostBatchHooks` (the single enqueue point for all write paths). FTS/geo/TTL/webhooks unaffected.
- Embedding worker `run()`: a failed job now parks until the breaker half-open deadline while the provider circuit is open, instead of instant requeue; `maxAttempts` still bounds failures.
- New `embedding_skip_test.go`; `go build` + `go test -run 'Embedding|Embed|Batch'` green.

**chaba** (this branch, commit 2c468c4ec7b):
- `scripts/nest/embed-pool-shim.py`: per-upstream slow-not-dead eviction — `EMBED_POOL_SLOW_MS` (8000) / `EMBED_POOL_SLOW_AFTER` (3): consecutive slow wins park the upstream for `DEAD_COOLDOWN_S`; `/health` exposes `slow_evicted`, `slow_ms`, `slow_after`. All 23+27 embed/ops shim tests pass.
- `stacks/idc03/mddb-cms/mddb-cms.container`: Image → `localhost/mddb:2.19.14-embedstorm` + `MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs`.
- Report: `docs/ssot/jobs/mddb/2026-12-18-embed-storm-resilience.yml`.

**Live on idc03 (applied ~20:56-20:57 ICT):**
- `podman save|ssh load` of `localhost/mddb:2.19.14-embedstorm` (6f2e638eadd6, built on tony-dell); live quadlet repinned + env added (backup `.bak-20261218-embedstorm`); daemon-reload + restart; `/health` 200 at 20:57:40 (~70s rebuild, expected window).
- Updated `embed-pool-shim.py` copied into idc03 exec checkout + `embed-pool-shim.service` restarted; `/health` confirms `slow_ms=8000 slow_after=3`. chaba-repo-sync autostash preserves it until this branch merges.

## Verified

- **(a) skip works:** `pendingEmbeddings` 4998 → ~30-76; ZERO `collection=job-runs` embed jobs since restart; writes still land (write-tx +112/min).
- **(b) breaker parks:** journal 21:00:27 `circuit open backoff=30s consecutiveFailures=8` → re-opened 1m→2m→4m; `requeueing job` lines stop during open windows (jobs park until half-open).
- **(c) shim eviction live:** post-restart `/health` shows `100.72.146.39` defer upstream `slow_evicted=true` (wins=9, last_ms=10996) — the exact slow-not-dead case; 4 other upstreams in dead-cooldown.
- **CPU/load caveat (honest):** mddb-cms CPU% did NOT clearly drop inside the session window — ~28% right after index load, then 137-144% during post-restart catch-up (vector-index rebuild 353k docs/1m54s, startup stats walk took=4m58s nextAfter=1h, backlog drain, upstream flapping). go_goroutines=20, GC pause trivial — residual CPU is write/search/index work, not embed queue churn (queue ~30 vs 4998). Upstream tony-omen recovered mid-window (wins=132) which also masks the fix's effect. Steady-state CPU needs the next hour; if it stays >100%, the residual is the write/search path on a 353k-vector DB — noted in the report as follow-up scope (MEM-0132 covers the broader collection embed policy + scalable stats walk).

## How to verify

- `ssh idc03 'podman stats --no-stream mddb-cms; journalctl --user -u mddb-cms.service --since "1 hour ago" | grep -E "circuit open|collection=job-runs"'`
- `curl -s http://100.102.134.91:11436/health | jq '.stats, .slow_ms'`
- `curl -s http://100.102.134.91:11027/v1/indexing-status`
- Rollback: repin quadlet to `2.19.14-quantpersist` + drop skip env + restart; `git checkout` shim file on idc03 + restart embed-pool-shim.

lessons:
- mddb embed breaker pauses attempts but failed jobs still requeue instantly — parking on breaker.open() is the missing half; both are needed.
- podman stats CPUPerc right after an mddb restart is meaningless — vector-index rebuild + startup stats walk (~2-7min on cms-scale DBs) dominate; measure steady state ≥30min later.
- embed-pool-shim tests inject bare `_stats` dicts — new stat keys must use `.get()` or tests KeyError.
- mddb-fork commits need `git rm --cached` on the stale `mddbd-linux-amd64` build artifact before amend — `git add -A services/mddbd` sweeps it in.
