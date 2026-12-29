# Decision-plane eval — open-weight System-1 models on card-judgment

packet: `decision-models-card-judgment-eval` · arm hosts: tony-omen + idc02 + mn01 (per-arm host in arms table) · created 2026-12-29T18:48Z · spend $0

## Arms

- `elephant-1` (not run): baselabs/elephant-1 — NOT RUN (9B, same CUDA engine; hosted spend-gated)
- `jevos` (ran): jevos-v5 OpenVINO int8, idc03:8017 /v1/systemone
- `jevos-partial` (ran): jevos-v5 PARTIAL 39/94 on corpus-v4 — idc03 saturated (llama-server 168%/4c), inference wedged; metrics rebuilt from run log, no latency/calibration
- `jevstudent` (ran): jev-student-distilmulti /v1/systemone
- `joey-1` (not run): baselabs/joey-1 — NOT RUN (engine CUDA-only; host GPU 4GB VRAM/~1.4GB free vs ~4.2GB needed; hosted Baseten arm spend-gated)
- `kev-08b` (ran): jaredpalmer/kev-0.8b (Qwen3.5-0.8B-Base + LoRA + pointer head) kev.serve /v1/systemone, bf16 (CPU fallback pathologically slow — no fla/causal-conv1d kernels)
- `kev-4b` (not run): jaredpalmer/kev-4b — NOT RUN (needs ~8GB RAM, host had ~8GB avail shared)
- `kev-9b` (not run): jaredpalmer/kev-9b — NOT RUN (~18GB bf16, exceeds host RAM)
- `laya-en` (ran): convaiinnovations/laya (english, ModernBERT-large 421M) in-process CPU torch
- `laya-ml` (ran): convaiinnovations/laya multilingual (mmBERT-base 322M) in-process CPU torch
- `laya-td` (ran): convaiinnovations/laya-typed-decisions (421M) in-process CPU torch
- `mammoth-1` (not run): baselabs/mammoth-1 — NOT RUN (27B; hosted spend-gated)
- `nimble-9b` (not run): bespokelabs/Bespoke-Nimble-9B — NOT RUN (LoRA on Qwen3.5-9B ~18GB; int8-ov variant ~9GB > 8GB avail RAM)

## Results (per corpus)

| arm | corpus | acc | deference | corr_prec | corr_rec | ECE | p50 ms | p95 ms | parse_fail |
|---|---|---|---|---|---|---|---|---|---|
| jevos | corpus | 0.638 | 0.787 | 1.000 | 0.700 | 0.113 | 16731 | 78193 | 5 |
| jevos-partial | corpus-v4 | 0.333 | 0.821 | 0.000 | 0.000 | - | - | - | 0 |
| jevstudent | corpus | 0.000 | 0.681 | 0.000 | 0.000 | - | 183 | 705 | 94 |
| jevstudent | corpus-v4 | 0.000 | 0.681 | 0.000 | 0.000 | - | 164 | 736 | 94 |
| kev-08b | corpus | 0.660 | 0.808 | 0.604 | 0.967 | 0.1884 | 1035 | 2308 | 0 |
| kev-08b | corpus-v4 | 0.660 | 0.787 | 0.806 | 0.967 | 0.2063 | 654 | 1488 | 0 |
| laya-en | corpus | 0.372 | 0.713 | 0.367 | 0.967 | 0.0155 | 16416 | 18214 | 0 |
| laya-en | corpus-v4 | 0.308 | 0.681 | 0.326 | 0.933 | 0.1357 | 13569 | 16597 | 0 |
| laya-ml | corpus | 0.340 | 0.638 | 0.350 | 0.700 | 0.2674 | 1414 | 4250 | 0 |
| laya-ml | corpus-v4 | 0.287 | 0.670 | 0.300 | 0.900 | 0.4524 | 737 | 2659 | 0 |
| laya-td | corpus | 0.362 | 0.692 | 0.591 | 0.433 | 0.0652 | 19520 | 24914 | 0 |
| laya-td | corpus-v4 | 0.277 | 0.681 | 0.474 | 0.600 | 0.0395 | 13441 | 15342 | 0 |

See `partial-v4-subset.md` — fair 39-case subset comparison for corpus-v4 (jevos run wedged at case 39/94 on saturated idc03; candidates recomputed on same cases).
