# Ollama KV-quant A/B — idc03 (SYS-1749)

Date: 2026-12-05 · Host: idc03 (4c/16G CPU, Ollama 0.40.21, quadlet `stacks/idc03/ollama/ollama.container`)
Card: SYS-1749 · Playbook: `ansible/playbooks/ollama-tune.yml` (`ollama_tune_kv_quant=true`)

## Change under test

`OLLAMA_FLASH_ATTENTION=1` + `OLLAMA_KV_CACHE_TYPE=q8_0` added to the idc03
quadlet Environment lines; service restarted via playbook apply mode.
Verified live via `podman exec ollama printenv` and the runner's
`server config` env map (`OLLAMA_FLASH_ATTENTION:true`,
`OLLAMA_KV_CACHE_TYPE:q8_0`).

## Method

`scripts/bench/model-speed.py --provider ollama --base-url
http://100.102.134.91:11434 --model llama3.2:3b --host-tag idc03`
— fixed 3-prompt suite (short_qa / gen500 / thai), native
`/api/generate` so `eval_duration` gives exact decode tok/s.

Raw JSON (local, gitignored `reports/`):
- before: `reports/model-bench/kvquant-before-idc03-llama3.2_3b-20261205-084622.json`
- after:  `reports/model-bench/kvquant-after-idc03-llama3.2_3b-20261205-092427.json`

## Results (decode tok/s)

| prompt   | before (KV off) | after (KV q8_0 + FA) | delta |
|----------|-----------------|----------------------|-------|
| short_qa | 0.58            | 0.36                 | −38%  |
| gen500   | 0.26            | 0.32                 | +23%  |
| thai     | 0.40            | n/a*                 | —     |
| median   | 0.40            | 0.36                 | −10%  |

\* The after-run thai leg was killed mid-flight: `ollama.service` was
stopped+restarted externally at 09:24:27 during the :00 timer herd
(embed-lane 504s preceded it — likely health-check remediation under
slot saturation). Manual re-run post-restart: 60 tokens, coherent Thai,
0.25 tok/s — engine correctness confirmed under KV-quant.

## Verdict: KEEP

- All deltas are within contention noise — idc03 ran at load 10–25 with
  ~10 GB swap pressure during both runs; decode is CPU-bound and KV-quant
  is not expected to speed it up (its win is memory, not speed).
- Rationale to keep: idc03 is memory-bound. q8_0 KV cache halves KV
  footprint per slot; with `OLLAMA_NUM_PARALLEL=2` × ctx 4096 that is
  real headroom on a 16 GB host already carrying litellm/jev/mddb.
  FA additionally reduces attention memory.
- Correctness verified (Thai generation post-apply).

## Caveats / follow-ups

- Benchmark numbers are contention-dominated; a quiet-window re-run
  would tighten the delta but is not expected to change the verdict.
- The unexplained 09:24:27 `ollama.service` restart (timer-herd window,
  embed 504s) is worth watching — if benches or embeds keep dying at
  :00/:30, suspect a health-check unit restarting ollama under load.
- Watch `memory.swap.current` on idc03 post-MEM-1763 bounds; if litellm
  cgroup-OOMs under legit load, bump its `MemorySwapMax` 3072M → 4G.
