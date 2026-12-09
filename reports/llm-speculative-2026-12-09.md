# Speculative decoding bench — llama.cpp draft-model on tony-omen GTX 1650

**Card:** `llm-speculative-decode-bench` · **Date:** 2026-12-09 · **Host:** tony-omen (GTX 1650 4GB, 50W cap, 12 cores)
**Verdict: NEGATIVE — do not add a llama.cpp-speculative leg on this host.** Best spec config measured ~38 tok/s vs ~47 tok/s baseline (**0.80x**). Under the card's own rule (<1.3x real-world gain ⇒ report negative): drop.

## Result table (fixed prompt suite, greedy, same session)

| Leg | Engine | Decode tok/s (median) | Warm tok/s | TTFT med |
|---|---|---|---|---|
| baseline | ollama `llama3.2:3b` (GPU-resident) | **47.31** | 46.69 | 10,049 ms |
| target-only | llama-server direct, same GGUF | **47.80** | 51.53 | **144 ms** |
| draft-spec | llama-server + `--model-draft` 1B Q4_K_M, `draft-simple` | 37.77 | 33.90 | 175 ms |

Artifacts: `reports/model-bench/spec-bench-tony-omen-{ollama-base,llama-target,llama-spec}-*.json` (3 legs × 4 runs × 3 prompts).

## Why it loses on this GPU

Spec decoding pays when target decode is *memory-bandwidth-bound* and extra compute is free. The 1650 is the opposite: it sits at its **50W power cap** (throttle flag `0x4` set under load, 1800MHz, 84C). Every draft-token forward pass directly competes for the same SM time.

- Acceptance: **0.63–0.77 EN** (mean accepted len 2.9–3.3/round), **~0.49 TH** — the 1B draft is noticeably weaker on Thai.
- `n_max` sweep: n=2 → 37.9 tok/s (60% acc), n=3 (default) → ~38, n=8 → **15 tok/s** (24% acc, wasted draft compute). No setting rescues it.
- Parallel (`-np 2`, 2 concurrent streams): 23.7 + 27.4 ≈ **51 tok/s aggregate** — spec offers no advantage here either.
- `ngram-mod` (spec-default, model-free ngram spec): ~47 tok/s single probe — neutral, as expected for non-repetitive text.
- VRAM: target+draft ≈ **3.26GB**; with pinned bge-m3 (0.66GB) total ≈ 3.9GB — fits the 4GB card but leaves no headroom (and ollama's `KEEP_ALIVE=-1` residents must be evicted first or everything drops to ~9 tok/s — see gotchas).

## Quality check

Greedy outputs spec-vs-target-only: 1 of 2 prompts **bit-identical**; the other **diverged at ~token 40** — spec is lossless in distribution but batched-verify logits differ numerically from sequential decode, so argmax can flip on near-ties. Expected behavior; flag it if we ever wire this behind eval tooling that diffs outputs.

## How it was run (repro)

Binary: **ollama's bundled `llama-server`** (`/home/tony/ollama/lib/ollama/llama-server`, b631109b34) with
`CUDA_VISIBLE_DEVICES=0 GGML_BACKEND_PATH=.../cuda_v13/libggml-cuda.so LD_LIBRARY_PATH=.../lib/ollama:.../cuda_v13`.
Start script + GGUFs + logs live on omen: `~/bench/spec-decode/` (`start-spec.sh`). Weights: ollama `llama3.2:3b` blob (Q4_K_M, identical content to unsloth's) for target; `unsloth/Llama-3.2-1B-Instruct-Q4_K_M.gguf` (HF, public) for draft. Bartowski's GGUF repos are 401-gated — use unsloth.

```sh
llama-server --model ollama-llama3.2-3b-q4km.gguf \
  --model-draft Llama-3.2-1B-Instruct-Q4_K_M.gguf \
  --port 8010 -c 4096 -np 2 -ngl 99 \
  --cache-type-k q8_0 --cache-type-v q8_0 -ctkd q8_0 -ctvd q8_0 \
  --flash-attn on --spec-type draft-simple
```

Bench: `python3 scripts/bench/model-speed.py --targets scripts/bench/targets.spec-decode.yml --runs 4 --label spec-bench [--only <leg>]`

## Gotchas hit (for the next session)

- **`ggml-org/llama.cpp:server-cuda` container is pathological on sm_75**: starts in ~2min (PTX JIT), then decodes at ~8 tok/s while GPU shows 100% util. Avoid; ollama's vendored binary is the clean path (24s load, full speed).
- **New llama.cpp CLI**: `--model-draft` alone only *loads* the draft. Spec types are off by default — need `--spec-type draft-simple` (or `--spec-default` = ngram-mod). `--draft-max/--draft-min` are removed → `--spec-draft-n-max/-n-min`.
- **`--fit` auto-placer**: leaves layer 0 on CPU + kills Flash Attention (8 tok/s). Explicit `-ngl 99` prints "failed to fit … abort" but proceeds correctly when `--fit` isn't steering placement.
- **ollama `KEEP_ALIVE=-1` on omen pins every model ever loaded** — a second resident model silently GPU-contends (47→9.6 tok/s). Evict via `{"model":"X","keep_alive":0}` before benching.
- `pkill -f <pattern>` inside `ssh host 'bash -c "...pattern..."'` **matches the wrapper's own cmdline** — kills your session mid-command. Kill by port/pid instead (`ss -tlnp` → pid).

## Side-finding worth its own note

Direct llama-server's TTFT (~150ms) beats ollama's (~9-11s warm) by ~70x on identical weights/GPU — the ollama API path adds seconds of queue/handshake per call. If interactive local latency ever matters, a raw llama-server leg behind LiteLLM is already attractive *without* speculation. (Not wired; just observed.)

## Integration path (not done)

mcp-llama is a thin FastMCP HTTP wrapper over any llama-server (`LLAMA_URL`, `ansible/files/mcp-scripts/run-llama-mcp.sh`). A spec leg would be: persistent llama-server unit on the target host → LiteLLM model entry → optional mcp-llama alias. On omen the recommendation is **drop**; revisit only if a bandwidth-bound GPU (idle SMs during decode) joins the fleet.
