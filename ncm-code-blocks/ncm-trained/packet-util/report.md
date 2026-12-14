# Pack VQ-VAE codebook utilisation — diagnostic result

Card **OPS-1325**. No gate, no training, no spend. Measured on 600 train and
200 held-out pack variants using the trained `runs/ncm-pack/tokenizer.pt`.

## Result

| level | unique codes (train / heldout) | entropy bits (heldout) |
|---|---|---|
| 0–9 | 1 / 1 | 0.0 |
| 10 | 2 / 2 | 0.25 |
| 11 | 3 / 3 | 0.50 |

All 12 codebooks have 128 entries. Levels 0–9 collapsed to a single code in
both splits; the last two levels use 2 and 3 codes. This is real codebook
collapse, not the `codes/level=0,...` training-log artifact we had hoped for.

## Implications

- The earlier `l0_unique=1` observation was not a quirk: the tokenizer encodes
  almost no information in any coarse level. The "realistic-L0" diagnostic
  passed only because a tokenizer-derived code (even a constant one) is in the
  learned code range, not because L0 carries block identity.
- The pack-token Stage 2's train/eval gap is consistent with a near-constant
  code representation: predicting codes under corruption is easy, sampling a
  meaningful skeleton from it is not.
- Variant B's premise — Jev/nest picks the block, NCM fills detail — needs a
  tokenizer whose coarse levels actually encode the chosen block. That is the
  open problem; it is not established by the current tokenizer.

Next work would need a NEW pre-registered tokenizer experiment (e.g., adjust
nested-dropout / commitment settings, longer training, or encode block identity
explicitly), not a retune of any failed gate.

## Correction (2026-11-27)

A follow-up check initially appeared to contradict collapse because direct and
code-only "accuracy" were both 0.841. That metric was dominated by padding:
**76.8% of positions are PAD**, and pad-excluded accuracy is only **0.301** for
both paths. So the decoder sees essentially collapsed codes, and the collapse
finding stands. This also invalidates the pack-token Stage 1 gate result of
0.83758 — that number included padding and would be 0.301 on real tokens,
below the 0.50 floor. No adoption follows from the pack-token pipeline.
