# Dispatch outcome — mddb-embed-throughput-idc03

## What was found

The card's premise is outdated: **the embed path is not the bottleneck.**
mddb-cms :11027 already embeds through embed-pool-shim :11436
(gemini-ollama-proxy, bge-m3 @ ~880ms upstream) — spec item (1) required
no config change. Live probing at ~21:20–21:40 ICT showed the real wedge
mechanism:

- **Host CPU saturation**: idc03 (4 cores) at 0% idle, load ~10–12,
  mddbd ~165% CPU; disk is fine (sda w_await ~2ms). Every /v1/add
  serializes through the single bbolt writer + FTS commit + meta writes
  and starves — journal shows handlers at `elapsed=8m50s` vs the 120s
  `MDDB_HTTP_WRITE_TIMEOUT`.
- **Restart amplifier**: each restart costs ~73s bbolt open + ~3min
  rebuild of all 20 vector indexes (354k vectors, `reason="no checkpoint"`
  — only chaba-glossary has quantization=int8 so only it persists `.ann`)
  + ~5–6min stats walk + write catch-up storm. The watchdog burned its
  6/day restart cap by 18:12; each restart re-saturates the box.
- **Embed queue is volatile**: in-memory PerKey buffer (4000, 2s wait,
  then park); restart wipes pending embeds. `/v1/add` has no admission
  backpressure — handlers block ~9min instead of fast-failing.
- **Embedding gaps measured** (`/v1/stats` docs vs `/v1/vector-stats`
  embedded): job-runs 221,423/553,143 unembedded — **intentional**
  (`MDDB_EMBEDDING_SKIP_COLLECTIONS=job-runs`; do NOT reindex);
  infrastructure-ssot 1,239/20,347 real wedge-window loss; ~80 scattered
  small gaps elsewhere.
- **Coverage gap**: daily `mddb-vector-reindex` only targets leader
  :11023 — the cms plane had no reindex coverage, so cms gaps never
  self-healed.

## What changed (commit cc4d7ddad78 on dispatch branch)

- `scripts/mddb/vector-reindex.py`: new `MDDB_REINDEX_SKIP_COLLECTIONS`
  env — comma-separated collections excluded from launch, reported as
  `policy-skipped` in the summary ops event.
- `docs/ssot/infrastructure/ssot.jobs.yml`: new `mddb-cms-vector-reindex`
  job (con01, daily 06:30, 45m) targeting `:11027` with
  `MDDB_REINDEX_SKIP_COLLECTIONS=job-runs` — same embed-pool gate,
  queue backpressure, degrade abort as the leader sweep.
- `systemd/generated/con01/mddb-cms-vector-reindex.{service,timer}` +
  `docs/ssot/generated/jobs.con01.yml` rendered (`render-jobs.py
  --check`: 555 jobs OK; `jobs-render-drift.py --repo-only`: 0 fail).
- Trail doc: `docs/ssot/jobs/mddb/2026-12-19-mddb-cms-embed-path.yml`.

## Follow-ups carded

- **MEM-2768** `mddb-fork-cms-write-path-backpressure` (backlog): bounded
  writer queue / 429 fast-fail, durable embed queue, vector checkpoint
  coverage for non-quantized collections.
- Evidence comment added to `mddb-fork-collection-embed-policy-scalab-
  45de73` (39GB DB, job-runs 5.2M meta-index entries).
- Open decision for Tony: idc03 capacity — job-runs telemetry mass
  (553k docs / 5.2M meta) vs a 4-core host already running jev +
  llama + doc-archive.

## How to verify

- `python3 scripts/render-jobs.py --check` → OK 555 jobs.
- `python3 scripts/ops/jobs-render-drift.py --repo-only` → 0 fail.
- After merge + jobs-units-converge on con01: `systemctl --user list-
  timers mddb-cms-vector-reindex.timer`; first run emits a
  `vector_reindex` ops event listing per-collection embedded/skipped
  and `policy-skipped: job-runs`.
- The verify bar (p95 < 5s, queue < 100, zero restarts over 24h) is NOT
  met — service was still wedging at ~21:40 ICT; it requires the fork
  work in MEM-2768 plus a capacity decision.

spec_coverage:
  - item: "(1) point embed provider at gemini-ollama-proxy or Gemini embeddings API — check provider/model config, whether faster backend is a config change"
    status: done
    note: "Already on embed-pool-shim :11436 (gemini-ollama-proxy) bge-m3; live probe ~880ms. No change needed — trail doc findings[0]."
  - item: "(2) if staying on ollama, reduce contention (nice/CPUQuota on mddbd vs llama-server, or limit embed workers) and measure drain vs arrival"
    status: done
    note: "Investigation answered: embed isn't the bottleneck; contention is host CPU saturation (0% idle). Queue depth ~40-64/4000 — arrival outpaces nothing; writes starve on bbolt writer. nice/CPUQuota would worsen writes. trail doc findings[1-2]."
  - item: "(3) consider persisting embed queue or adding backpressure/429 instead of 39-min blocking handlers"
    status: partial
    note: "Assessed: queue is in-memory+park (restart loses pending embeds); /v1/add has no admission backpressure — fork changes required. Carded as MEM-2768 mddb-fork-cms-write-path-backpressure; not implemented (fork branch + image rebuild + staged rollout out of dispatch scope)."
  - item: "(4) assess whether docs written during wedge windows need re-embedding/reindex"
    status: done
    note: "Measured per-collection gaps; job-runs 221k gap is intentional (skip policy — excluded); infrastructure-ssot 1,239 + ~80 scattered are real. Remediation: new con01 job mddb-cms-vector-reindex (:11027, skip job-runs) declared + rendered; pending merge/install."
  - item: "Verify: sustained /v1/add p95 < 5s over 24h with queue depth < 100, zero wedge-watchdog restarts"
    status: not-done
    note: "Service still wedging at ~21:40 ICT (watchdog cap exhausted, probes failing). Requires MEM-2768 fork work + idc03 capacity decision; cannot be met by config changes in this worktree."

lessons:
  - mddb vector checkpoints only persist for quantized collections — a collection needs quantization=int8 (or fork flat-index persistence) or every restart rebuilds all vectors; check *.ann files per collection, not just indexPersistence flag.
  - vector-reindex.py now supports MDDB_REINDEX_SKIP_COLLECTIONS — any sweep against a plane with MDDB_EMBEDDING_SKIP_COLLECTIONS collections MUST set it or it re-embeds the skip list (job-runs = ~221k docs storm profile).
  - cms-plane (:11027) and leader (:11023) mddb instances have separate vector indexes and separate reindex coverage — a sweep on one does nothing for the other.
  - When /v1/add handlers exceed MDDB_HTTP_WRITE_TIMEOUT but embed queue depth stays low, suspect serialized-writer/CPU starvation, not the embed path — check iostat await + per-thread CPU before blaming embeddings.
  - ssot.jobs.yml changes need render-jobs.py --host <each repo host> AND render-jobs-catalog.py before commit — the pre-commit drift gate checks both.
