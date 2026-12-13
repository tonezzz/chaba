# Trained NCM pipeline on pack tokens — Stage 1 PASS, Stage 2 gate FAIL

Card **OPS-1325**. Gates declared before training in `pre-registration.json`.

## Data

5,400 augmented variants of 71 real pack.yml files (81-token vocabulary),
440 held-out variants from excluded packs. The augmentation is synthetic —
not additional real packs. This is a first feasibility port, not a production
model.

## Stage 1 — PASS

Multiscale residual VQ-VAE (5.20M params), 250 updates / batch 64, CPU 579s.
Held-out reconstruction: accuracy **0.83758**, CE 0.5867, gate floor 0.50.

## Stage 2 — FAIL

Level-parallel transformer (3.59M params), 100 updates / batch 64, CPU 2153s.
Training loss 5.037 → 2.485, code accuracy 0.007 → 0.752. But on 100 held-out
variants with a **given** level-0 code (Variant B conditioning):

| metric | value |
|---|---|
| produce-token rate | **0.000** (gate floor 0.05) |
| mean token-set F1 | 0.018 |

Verdict **stop**. The training/eval gap is large: code prediction under
corruption learned, but unconditional generation with a fixed L0 code did not
produce pack-shaped skeletons. Possible causes (not investigated after the
failed gate): tiny real corpus + synthetic augmentation, L0 conditioning
mismatch, or too few updates. Per the pre-registered rule there is no retune.

Operational notes: two CPU fixes were needed before training —
`vocab_size` length 12 → 11 (`query_level0=False`) and
`ATEN_CPU_CAPABILITY=default` + `MKL_ENABLE_INSTRUCTIONS=AVX2` to avoid SIGILL.
The eval initially failed because `generate()` needs `idx` when
`query_level0=False`; it was re-run with a given L0 code. No paid spend, no GPU.
