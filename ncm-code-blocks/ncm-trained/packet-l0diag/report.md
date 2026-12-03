# Realistic-L0 diagnostic — gate PASS, verdict watch

Card **OPS-1325**. New pre-registered diagnostic (declared before evaluation):
re-run the SAME trained pack-token generator with level-0 codes produced by
the trained tokenizer from 100 held-out pack variants, instead of `idx=zeros`.
No retraining, no spend, no GPU.

## Result

| metric | zeros L0 (failed Stage 2 eval) | tokenizer L0 (this diagnostic) |
|---|---|---|
| produce-token rate | 0.000 | **1.000** |
| mean token-set F1 | 0.018 | 0.385 |
| unique L0 codes | 1 (zero) | **1** |

Pre-registered gate (produce_rate >= 0.05): **PASS**.

## Interpretation

The Stage 2 failure was largely a conditioning mismatch: a zero level-0 code
is out of the tokenizer's learned code range, while a tokenizer-derived L0
code — even a single, constant one — yields pack-shaped skeletons with a
10x+ improvement in token F1. So the trained pipeline is more capable than the
failed gate suggested.

**Important caveat:** `l0_unique=1` — the VQ-VAE collapsed every held-out pack
variant to the same level-0 code. L0 therefore carries no discriminative
information about which block to use, so Variant B's "L0 chosen by Jev/nest"
is not represented by this tokenizer. That is the next problem to solve, not
a result to overclaim: this diagnostic shows learnability, not block choice.
