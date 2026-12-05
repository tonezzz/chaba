# Dispatch outcome — gpu-queue job 706 / yomi_summary failures (2026-12-05)

Card: `gpu-queue-reap-stuck-job-706-yomi-summar-f95820` (OPS-1639)

## What was found

- **Job 706 is resolved.** Rows 638/706/707 are all `failed` with
  `completed_at=2026-12-02 10:30:20Z` and `[reaped: stale running job]` —
  the 2026-12-02 deploy (atomic `claimNextJob` + reaper) worked. Live
  `/health` on tony-dell:3001 shows 0 pending / 0 running.
- **A stuck-job reaper already exists and is live.** `db.reapStaleRunningJobs()`
  (default `GPU_QUEUE_STALE_SECONDS=1800`) runs at startup and every 5 min in
  both `index.mjs` (gpu-queue container) and `auto-processor.mjs`
  (gpu-queue-processor) on tony-dell — verified the deployed runtime files
  contain it. Nothing to add.
- **Failure triage:** lifetime yomi_summary is now completed=391 /
  failed=292 / cancelled=2 (was 248/191 when carded). ~94% of failures are
  `Llama API timeout after 90s` — the client-side AbortController in
  `orchestrator.mjs`, not a queue bug. Failed jobs avg 3104-char prompts vs
  2199 for completed, but ~1/3 of short prompts fail too: it is latency, not
  just size. Completed p50=38s, p90=76s — the 90s ceiling sat inside the
  normal band.
- **Backend root cause (tony-omen :8008 → ollama):** GTX 1650 with only ~4GB
  VRAM, ~1.1GiB free under resident models → yomi models offload a few
  layers and run mostly on CPU; host load ~10; model cold-load ~47s;
  `nvidia-smi` broken (kernel module 595.99.02 vs NVML lib 595.112 →
  "GPU discovery watchdog timed out" in ollama logs — likely needs a
  reboot). Live probe: a real 2174-char prompt via the actual queue path
  (Phi-3-mini alias → phi3:latest) completed in **115.3s**; even "Say OK"
  took 85.5s. The producer's fallback (idc03 tunnel → tony-dell ollama) is
  also saturated (~2.8 tok/s prompt processing, 7G swap peak).

## What changed

- `scripts/gpu-queue/orchestrator.mjs` (commit `0bab3849128` on the dispatch
  branch): yomi_summary and yomi_daily_batch LLM abort ceiling raised
  90s → **110s**, env-tunable via `GPU_QUEUE_LLM_TIMEOUT_MS`. Still under
  the gpu-llama-worker's 120s upstream timeout. Error strings now report
  the configured value. Expect a meaningful drop in the ~40–50%/day
  failure rate, not elimination — capacity is the deeper issue.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-05-gpu-queue-yomi-timeout-triage.yml`.

## How to verify

- `curl -s http://100.68.142.13:3001/health` → `running_job: null`.
- `ssh tony-dell 'docker exec chaba-postgres-16 psql -U chaba -d chaba -c
  "SELECT id,status,error FROM gpu_queue_jobs WHERE id IN (638,706,707)"'`
  → all `failed` / `[reaped: stale running job]`.
- After the timeout change is deployed to tony-dell's runtime checkout and
  containers restart, watch `gpu_queue_jobs` yomi_summary failure rate —
  failures should shift from exactly-90s aborts to fewer/longer-tail only.

## Open items (need Tony/host action — not done unattended)

- **Reboot tony-omen** to fix the NVIDIA driver mismatch (595.99 kernel
  module vs 595.112 userspace); until then GPU offload is degraded.
- `yomi-process.service` on tony-omen is dead: `EnvironmentFile
  ~/.config/secrets/yomi-process.env` missing → fails every timer tick.
  Likely obsolete since the producer moved to idc03 `yomi-update-all`;
  retire or restore per host-hygiene rules.
- If the failure rate stays high after the timeout bump: repoint
  `GPU_LLAMA_URL` to a faster backend, or lower the yomi_summary prompt cap
  (`manageContextLength` MAX_CONTEXT_LENGTH=6000).

lessons:
- gpu-queue :3001 is tailnet-reachable from mn01 (`http://100.68.142.13:3001/health`) and its Postgres is `docker exec chaba-postgres-16 psql -U chaba -d chaba` on tony-dell — fast triage without deploying anything.
- The 2026-12-02 OPS-1639 fix (claimNextJob + reapStaleRunningJobs) was already deployed; this card's remaining work was verification + failure-rate triage — check card comms before re-doing work.
- orchestrator.mjs hardcodes model `Phi-3-mini-4k-instruct-q4` for all yomi job types and ignores `params.model`; the omen shim aliases it to `phi3:latest` — benchmark the alias path, not the params model.
- tony-omen ollama latency is wildly variable (85s for "Say OK" under load ~10); a 90s client timeout inside a 120s worker timeout guarantees a failure band — keep client ceilings ~10s under upstream.
- nvidia-smi NVML mismatch on omen (kernel 595.99 vs lib 595.112) silently degrades GPU offload — check `journalctl --user -u ollama` for "GPU discovery watchdog timed out" when inference is slow.
