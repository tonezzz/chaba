# Dispatch outcome — embed-probe-reindex-self-dos (2026-12-06)

## What was found

Root cause chain confirmed against the code:

1. `scripts/ada/embed-probe.py check_provider_health()` reads
   gemini-ollama-proxy `:11435/health` circuits — but since the 2026-11-28
   bge-m3 migration BOTH mddb planes embed through **embed-pool-shim
   `:11436`**. The proxy is out of the embed path, so its circuits read
   `circuits_open=none consec_fail=0` while the shim 504'd every batch →
   `providers_degraded=False` → the probe's down→up recovery transition
   fired `_kick_reindex()`.
2. `scripts/mddb/vector-reindex.py` then swept 66 collections / ~242k
   docs through a pool with 1–2 weak upstreams (tony-omen saturated,
   GPU driver mismatch).
3. No backpressure existed between job submission and the mddb embed
   queue (verified live: queue depth is 4000/4000 right now).

## What changed (branch dispatch/20261206-111335-root-cause-chain-1-embed-probe)

- `scripts/ada/embed-probe.py` — new `check_embed_shim()`: shim `/health`
  upstream liveness (degraded when unreachable or all primaries in
  dead-cooldown) **plus one real `POST /api/embed`** (20s timeout >
  shim's 16s race budget). Emits `embed_shim_degraded/restored` events.
  Reindex gate is now `proxy_degraded OR shim_degraded`, and
  `_kick_reindex()` suppresses kicks while degraded AND rate-limits to
  `MDDB_REINDEX_MIN_INTERVAL_S` (default 6h) — applied to both the
  recovery and indexSize=0 kick paths.
- `scripts/mddb/vector-reindex.py` — pre-flight embed gate
  (`MDDB_EMBED_HEALTH_URL`, aborts sweep with ops-event when <1 primary
  alive), per-launch queue backpressure (`MDDB_REINDEX_MAX_QUEUE_DEPTH`
  default 2500), mid-sweep degraded abort after any collection reports
  embed failures, optional `MDDB_REINDEX_MAX_DOCS` cap.
- `scripts/render-jobs.py` — new `start_limit_interval` +
  `start_limit_burst` job fields → `StartLimitIntervalSec`/
  `StartLimitBurst` (rate-limits timer AND manual starts).
- `docs/ssot/infrastructure/ssot.jobs.yml` — mddb-vector-reindex:
  start_limit 3/6h + `MDDB_EMBED_HEALTH_URL` +
  `MDDB_REINDEX_MAX_QUEUE_DEPTH=2500`.
- `systemd/generated/con01/mddb-vector-reindex.service` — regenerated.
- `docs/ssot/jobs/mddb/2026-12-06-embed-probe-reindex-self-dos.yml` —
  full runbook: per-fix evaluation (a–d), deploy notes, verification.

## Fix (d) verdict

Already covered: earlyoom active on idc03 since 2026-12-05, litellm has
MemoryHigh/Max/SwapMax + OOMScoreAdjust=500 + CPUWeight=1000 gateway.
The fuse-overlayfs D-state wedge is a kernel stall under *global* swap
exhaustion — removing the self-DoS trigger (a–c) removes the pressure
source. Residual option documented in the job doc, not changed blind.

## How to verify

- `python3 -m py_compile` clean on all three scripts.
- Live smoke from con01: `check_embed_shim()` →
  `upstreams=2/2alive defer=1/2 embed_probe=ok 3297ms`, degraded=False;
  `_embed_gate_ok()` → True; `_queue_depth()` → 4000 (backpressure would
  correctly hold launches).
- `python3 scripts/render-jobs.py --check` → OK 337 jobs; con01
  generated diff limited to mddb-vector-reindex.service.
- `pytest tests/ops/test_render_jobs.py` → 34 pass, 1 PRE-EXISTING
  failure (`GeneratedTree` drift on idc02/idc03/tony_omen — verified
  identical on clean HEAD via stash; unrelated manifest/generated skew,
  card-worthy separately).

## Deploy notes (not done — dispatch is repo-only)

- Scripts propagate via checkout sync; the idc03 hand-installed
  `mddb-vector-reindex.service` inherits all script-side gates
  automatically but is outside ssot.jobs.yml (can't get start_limit
  until codified — flagged in job doc).
- con01 unit needs `render-jobs.py --host con01 --install` for
  start_limit + env.

lessons:
- mddb /health provider circuits describe gemini-ollama-proxy :11435 — since the 2026-11-28 bge-m3 migration the real embed path is embed-pool-shim :11436; health consumers must check the shim.
- embed-pool-shim deployed EMBED_POOL_TIMEOUT_S=16 — embed health probes need >16s timeout or slow-but-healthy embeds false-FAIL.
- Live embed queue was 4000/4000 during verification — backpressure is not theoretical.
- ssot.jobs.yml has pre-existing manifest/generated drift (idc02/idc03/tony_omen) failing test_render_jobs GeneratedTree on clean HEAD.
- idc03's probe-kicked mddb-vector-reindex.service is a hand unit outside ssot.jobs.yml — script gates propagate via checkout sync, unit governance cannot reach it until codified.
