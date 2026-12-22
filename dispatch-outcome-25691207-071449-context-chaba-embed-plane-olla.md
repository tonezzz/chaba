# dispatch outcome — tei-hf-serving-eval (2026-12-07)

## What was done

Bench/eval only (scope gate held — no embed-pool/mddb/LiteLLM/prod
routing changes). Stood up pinned `text-embeddings-inference:cpu-1.10.1`
(and attempted `turing-1.10.1` CUDA) as isolated quadlets on tony-omen,
plus a rerank eval lane on con01 when omen saturated.

- **Phase A**: 6 quadlets committed (`ansible/files/{tony-omen,con01}/
  containers/tei-*.container`), converged via container-quadlet-converge,
  declared `expected_state: inactive` in `ssot.audit.hosts.yml`. Embed
  CPU unit verified: /health 200, /info embedding 1024d, cold start
  ~8.5 min.
- **Phase B**: parity **PASS** — cosine(ollama bge-m3, TEI bge-m3)
  min 0.999553 / p50 0.999962 / mean 0.999949, n=420 incl. 120 Thai
  (gate min≥0.999). Perf: TEI-CPU ~0.13 docs/s vs Ollama ~1.0–1.4 docs/s
  under omen load — no CPU throughput win; CUDA backend untested (pull
  never completed under saturation).
- **Phase C**: infra proven end-to-end (TEI /rerank serving verified,
  chunked at max_client_batch_size=32). Partial-n results positive:
  gte +0.137, bge +0.114 nDCG@10 vs dense baseline on completed EN
  queries (n=11/5; TH not reached) — **inconclusive vs the +0.03 gate**;
  follow-up card recommended to finish n=48 on con01.
- **Phase D**: deferred per gate (Thai parity strong).

## Result / how to verify

Report: `docs/reports/tei-eval-2026-12-07.md` (+ `reports/` working copy);
raw artifacts `docs/reports/tei-eval-2026-12-07/` (parity JSON, rerank
partials). Commits `64d6af2`, `c1ac784` on the dispatch branch.
Verify: `git show --stat HEAD~1..HEAD`; units are stopped but declared —
`systemctl --user start tei-rerank-bge` on con01 resumes the eval lane;
rerun `scripts/ada/tei-rerank-eval.py --rerank http://100.72.146.39:11441`.

## Follow-ups (carded via comms)

1. Complete Phase C rerank eval to n=48 on con01 (quiet window).
2. TEI-CUDA embed bench on omen (turing-1.10.1 pull + VRAM check).
3. If rerank gate passes: LiteLLM TEI rerank lane (integration path noted,
   not wired).

lessons:
- TEI quadlets need `TimeoutStartSec=1200` — default 90s kills multi-GB image pulls/model downloads mid-start.
- TEI `/rerank` rejects >32 texts/call (max_client_batch_size) with HTTP 422 — chunk pools.
- Candle reranker warmup OOMs at default max_batch_tokens=16384 under MemoryMax; `--max-batch-tokens 4096` + warm sequentially fixed it on con01.
- omen saturated to load 40-50 during eval; con01 (declared fallback, CPU-only OK for candle) was the viable rerank lane — check host load before staging TEI bring-up.
- `Device=` is invalid quadlet syntax; omen containers.conf injects nvidia CDI device ambiently — GPU access needs no quadlet key.
