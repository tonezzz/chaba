# Dispatch outcome — ollama-idc03-040-upgrade-kvquant (BEN-1734 follow-up)

## What was done

- **Item 1 (idc03 ollama 0.35.1→0.40.x):** verified already complete —
  `/api/version` = `0.40.21`, env `NUM_PARALLEL=2 / KEEP_ALIVE=30m /
  MAX_LOADED_MODELS=3` live in container (playbook `verify` mode green).
  The upgrade ran 2026-12-04 ~20:20 per card comms.
- **Item 2 (KV-quant A/B, idc03 only):** ran the A/B. The gated apply
  (`ollama_tune_kv_quant=true`) was executed at 08:46–47 from
  **tony-macbook** (ansible-run ledger comm, rc=0) mid-way through my
  kv-off baseline bench; a second unexplained clean restart at 09:24
  killed more runs. Salvaged data: kv-off partial model-speed on
  0.40.21 + kv-on model-speed run0 + full kv-on parallel-probe
  (N=1,2). Same-version decode: kv-on 0.45–0.55 tok/s vs kv-off
  0.27–0.52 — **no regression**; N=2 parallel scaling intact (~2x);
  q8_0 halves KV RAM on a swap-critical host.
- **Verdict: KEEP** `ollama_tune_kv_quant` on idc03 — flag left applied
  (matches Tony's own apply). Rollback path documented.

## Deliverables

- `docs/reports/ollama-kvquant-2026-12-05.md` — full A/B report + rollback.
- `docs/reports/ollama-kvquant-2026-12-05/` — 4 durable bench JSONs.
- `docs/ssot/jobs/bench/2026-12-05-ollama-idc03-kvquant.yml` — job trail.
- Card comms posted at pickup, concurrency note, and final DONE.
- Commit `c8865389c13` on `dispatch/25691205-073516-follow-up-to-ben-1734-docs-rep`.

## How to verify

- `ssh idc03 'podman exec ollama printenv | grep -E "KV_CACHE|FLASH"'`
  → `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_FLASH_ATTENTION=1`.
- `curl -s http://100.102.134.91:11434/api/version` → `0.40.21`.
- Report tables vs `docs/reports/ollama-tune-bench-2026-12-04/` after-*.

## Notes for operator

- Two mid-bench ollama restarts (08:46 macbook apply, 09:24 unexplained
  ssh-from-tony-dell restart) truncated both control arms — if a fully
  clean A/B is wanted, re-run benches in a quiet window; current verdict
  rests on same-version partial data + memory benefit.
- Out of scope per card: kk-mac ≥0.40.17 (KK sudo) and omen 19-model
  dedupe remain Tony/KK decisions.

lessons:
- ansible-run.sh ledger is per-host — a gated apply from tony-macbook posts the board-api comm but never appears in tony-dell's ansible-runs.jsonl; check card comms for "ansible-run playbook" lines to detect concurrent applies.
- Any ollama restart mid-bench silently truncates control/treatment arms (connection refused); before starting a multi-hour bench on a shared host, check the card comms for other actors and expect retries.
- First request after an ollama restart pays cold model load inside the probe timeout — a "timed out" N=1 run0 on a freshly restarted server is load, not decode failure; weight warm-run numbers.
- On contention-bound CPU ollama hosts, only same-version same-window A/B deltas are meaningful — cross-day or cross-version comparisons (0.35.1 after-* vs 0.40.21 now) conflate upgrade + traffic noise.
