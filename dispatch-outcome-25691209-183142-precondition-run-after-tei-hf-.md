# Dispatch outcome — llm-speculative-decode-bench (attempt 2, tony-dell)

## What was done

Verified preconditions (SYS-2038 closed out 12-08; omen load ~0.4 load/core — normalized; GPU window free — tei-cuda-leg-vram-budget's live claim on mn01 is merge-conflict work, not GPU), claimed the window via card comms, then benched llama.cpp speculative decoding on tony-omen's GTX 1650 4GB with the fixed `model-speed.py` suite:

- **baseline** — ollama `llama3.2:3b` GPU: **47.31 tok/s** median decode, TTFT ~10s
- **target-only** — raw `llama-server` (ollama-vendored binary, cuda_v13 backend), same Q4_K_M weights: **47.80 tok/s**, TTFT **144ms** (engine parity; ollama adds ~70x TTFT overhead)
- **draft-spec** — same server + `--model-draft` Llama-3.2-1B Q4_K_M (`--spec-type draft-simple`, n_max default 3): **37.77 tok/s** (0.80x of baseline). Tuning: n_max=2 → 37.9, n_max=8 → 15.0. Acceptance 0.63–0.77 EN / ~0.49 TH. 2-parallel aggregate ~51 tok/s. Greedy spot-check: 1/2 outputs bit-identical, 1 diverged mid-gen (batched-verify numerics — expected, not a bug).

## Result

**NEGATIVE — recommendation: drop.** On this power-capped GPU (50W, throttling flag set under load) draft compute competes for the same SMs; spec is a ~20% regression at every setting tried. No new LiteLLM leg proposed. Integration path (llama-server unit → LiteLLM entry → mcp-llama `LLAMA_URL` wrapper) documented in the report for a future bandwidth-bound GPU.

## Deliverables

- `reports/llm-speculative-2026-12-09.md` — full write-up (data, why, gotchas, repro)
- `reports/model-bench/spec-bench-*.json` — 3 bench artifacts (committed with `git add -f`; `reports/*` is gitignored by default)
- `scripts/bench/targets.spec-decode.yml` — reusable 3-leg target file
- Repro assets on omen `~/bench/spec-decode/` (GGUFs, `start-spec.sh`, logs). Bench processes all killed; bge-m3 re-pinned (0.66GB VRAM), ports 8010/8011 free.

## Verify

`git log -1` = 5741d70729f; re-run any leg:
`python3 scripts/bench/model-speed.py --targets scripts/bench/targets.spec-decode.yml --runs 4 --label recheck --only llama-target`
(start a server first: `ssh tony-omen 'nohup ~/bench/spec-decode/start-spec.sh >/tmp/spec.log 2>&1 &'`)

lessons:
- ggml-org server-cuda container is pathological on sm_75 (PTX JIT → 8 tok/s at 100% GPU util); use ollama's bundled llama-server with GGML_BACKEND_PATH+LD_LIBRARY_PATH → cuda_v13 instead.
- New llama.cpp CLI: --model-draft only loads the draft; spec needs --spec-type draft-simple (--spec-default = ngram-mod). --draft-max/-min removed → --spec-draft-n-max/-min.
- ollama KEEP_ALIVE=-1 on omen pins every model ever loaded — stale residents silently GPU-contend (47→9.6 tok/s); evict with {"model":"X","keep_alive":0} before benching.
- pkill -f inside an ssh 'bash -c' wrapper matches the wrapper's own cmdline and kills your session; kill by port/pid (ss -tlnp) instead.
- /tmp on tony-dell is a 7.5G tmpfs — large downloads belong under ~/, or stream curl|ssh to the target host.
