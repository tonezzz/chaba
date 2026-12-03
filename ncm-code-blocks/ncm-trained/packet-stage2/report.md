# Real NCM Stage 2 on frozen v2 tokenizer — gate PASS, verdict watch

Card **OPS-1325**. Pre-registration written before training
(`pre-registration.json`): loss must decrease and Sudoku wellformed rate
>= 0.05 on 100 held-out boards; failure would stop with no retuning.

## Training

Real level-parallel next-concept transformer (3.28M params) on the frozen
VQ-VAE from Stage 1 v2 (recon accuracy 0.803). 200 updates at batch 64, CPU,
9271s (~2.6h). Loss **2.966 → 0.641**; code accuracy **0.047 → 0.730**.

## Eval (100 held-out Sudoku boards)

| metric | value |
|---|---|
| wellformed | 1.000 |
| valid | 0.000 |
| solved | 0.000 |

Gate 1 (loss decreases): **PASS**. Gate 2 (wellformed >= 0.05): **PASS**.
Verdict **watch**.

## Honest reading

This is the first end-to-end **trained** NCM evidence in this exploration:
both learned stages work at a CPU-sized budget. But the generator produces
well-formed boards with **zero valid or solved** boards — the gates test that
learning happened, not Sudoku competence. The paper's Sudoku result used
much larger training budgets. No adoption, no production route.

The first orchestrated launch died with signal 4 after ~16s; a direct
faulthandler rerun completed normally. Pre-registration predates both. No
paid spend, no GPU.
