# Role-conditioned detail generator — both gates PASS, verdict watch

Card **OPS-1325**. Gates declared before training: held-out detail-token F1
>= 0.50 and produce-token rate >= 0.05 on 440 held-out pack variants.

## What changed

After both VQ tokenizers collapsed (Sudoku and pack) and the anti-collapse
attempt made it worse, this experiment drops the tokenizer entirely. A small
supervised MLP takes ONLY the block role (the block Jev/nest would choose)
and predicts all 81 detail tokens in one forward pass — a level-parallel
detail generator with explicit block identity, i.e. Variant B's premise
without the failed bottleneck.

## Result

| metric | value | gate |
|---|---|---|
| held-out detail F1 | **0.6765** | PASS (floor 0.50) |
| produce-token rate | **0.4545** | PASS (floor 0.05) |

Training loss 0.410 → 0.124 over 40 epochs, CPU, seconds. No paid spend, no GPU.

## Interpretation

Given a real block role, detail generation is learnable without a VQ tokenizer.
This supports the *composition* idea (choose block, generate detail) but is
**not NCM**: no multiscale tokenizer, no nested dropout, no next-concept
transformer. It also does not validate the earlier +1.000 Phase B delta — that
compared a different denoiser against a weak glue baseline.

Next useful work: drive the block role from live JevTeam choices instead of
the dataset label, and add the deterministic compatibility gate; that would be
an end-to-end Variant B lane without the tokenizer dependency.
