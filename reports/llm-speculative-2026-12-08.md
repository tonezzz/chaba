# LLM speculative-decoding bench — tony-omen GTX 1650 (2026-12-08)

Card: `llm-speculative-decode-bench` (BEN-2057). Question: does
llama.cpp server-side speculative decoding (draft + verify) beat
ollama's plain decode on the same 4 GB GPU by enough to justify a
LiteLLM local-chain leg?

## Setup

- Host: tony-omen, GTX 1650 4 GB (Turing, sm_75), driver 595.112.07.
- Pair: `Llama-3.2-1B-Instruct-Q4_K_M` draft ->
  `Llama-3.2-3B-Instruct-Q4_K_M` target (bartowski GGUFs, HF hub;
  same llama-3.2 tokenizer family — required for spec decode).
- Server: `ghcr.io/ggml-org/llama.cpp:server-cuda` via podman +
  nvidia-container-toolkit, port 127.0.0.1:8010.
- Baseline: ollama `llama3.2:3b` GPU-resident on 127.0.0.1:11434.
- Harness: `scripts/bench/spec-decode-bench.py` (same fixed 3-prompt
  SUITE + streamed TTFT/decode conventions as `scripts/bench/model-speed.py`).
- GPU window: coordinated with `tei-cuda-leg-vram-budget` dispatch via
  card comms — GPU benches ran only after that session released VRAM.

## Results

PENDING — see `reports/model-bench/spec-decode-20261208.json`.

## Recommendation

PENDING
