# Real NCM Stage 1, budget-matched (v2) — gate PASS

Card **OPS-1325**. New pre-registered experiment (`pre-registration.json`
written before training): 250 updates / batch 64 / 12k Sudoku boards, same
tokenizer config as v1, same 0.50 reconstruction gate; 0.90 from tracked
history recorded as a target, not a gate.

## Result

- Real multiscale residual VQ-VAE, 14.90M params, CPU, 722s.
- Reconstruction CE fell 2.89 → 0.283; held-out-style token accuracy
  **0.80343** on 200 boards.
- Gate floor 0.50: **PASS**. Tracked-history target 0.90: **not reached**.
- Verdict `watch` — Stage 1 tokenizer is genuinely trainable at this budget;
  v1's 0.297 failure was budget-bound, not an architecture limit.

## Scope

Stage 2 (the level-parallel next-concept transformer) was **not** trained in
this experiment — it was declared out of scope before the run. No paid spend,
no GPU. The `codes/level=0,...` training-log field appears to be a logging
artifact (reconstruction CE and accuracy both improved), but codebook
utilisation has not been independently verified.

## Next

A new pre-registered Stage 2 run on this frozen tokenizer, with Sudoku
generation metrics (wellformed / valid / solved), would be the first real
end-to-end NCM evidence for OPS-1325.
