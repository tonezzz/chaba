# Why our toy collapsed and the official checkpoint did not

## Measurement (pre-registered as an observational comparison, not a gated experiment)

Same 200 held-out boards from `data-v2/sudoku_train.pt`; frozen tokenizers;
identical segmentation of the 12-level indices (`v.vq.levels` = per-level
lengths `[1,2,4,6,9,13,18,26,37,50,67,89]`). No GPU, no paid spend.

| tokenizer | recon acc | mean codebook utilisation | mean entropy (max 4 bits) |
| --- | --- | --- | --- |
| official `sudoku/easy` | 1.00000 | 0.7917 | 3.2719 |
| our `runs/ncm-v2` (same data) | 0.80506 | 0.0990 | 0.2921 |
| our `runs/ncm-pack` | 0.83758 | 0.0097 | 0.0621 |

Official per-level unique codes / 16:
`14, 3, 12, 14, 2, 15, 15, 15, 15, 15, 16, 16`.
Ours (Sudoku v2): `1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 7`.
Ours (pack): `1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 3` out of 128.

## The architecture is not the difference

The `tokenizer.vqvae` block in our `configs/ncm-v2.yaml` is **byte-identical**
to the downloaded official `config.yaml`: same `embed_dim=256`,
`vqvae_vocab_size=[16]*12`, `manual_levels`, `decay=0.99`,
`commitment_cost=0.25`, `quant_resi`, `learned_l1_sampling/cascade`,
`fine_drop(prob=0.5, min_keep=1)`, and GroupNorm pre-quant. The official file
is its **eval** config; a separate training config was not released, so the
training recipe could differ.

## Evidence for the actual cause

`packet-v2/results.json` logs our tokenizer training (250 updates):

```
step  50 +237.1s  codes/level=0,0,0,0,0,0,0,0,0,0,0,0
step 100 +113.8s  codes/level=0,0,0,0,0,0,0,0,0,0,0,0
step 150 +112.5s  codes/level=0,0,0,0,0,0,0,0,0,0,0,0
step 200 +123.6s  codes/level=0,0,0,0,0,0,0,0,0,0,0,0
step 249 +125.0s  codes/level=0,0,0,0,0,0,0,0,0,0,0,0
```

`codes/level` is the count of **newly** hit codes since the previous log, so
all 16 codes were visited in the first 50 steps and **none** thereafter. With
`decay=0.99` EMA and no dead-code restart, codes that lose their cluster drift
onto the surviving centroids and are never reselected. Our trainer never
calls the quantizer's available `kmeans_init_level()` nor sets a positive
`restart_threshold`; both default to off. A 250-update CPU budget on 3,000
boards is also ~2 orders of magnitude short of a typical VQ-VAE tokenizer run.

This is consistent with a **training-recipe failure, not a representational
failure of NCM**.

## Functional confirmation that the official checkpoint is real

`generator_validity.json`: the 25.46M-parameter generator loads strictly and
greedy-decodes 16 held-out puzzles into **16/16 valid Sudoku boards**, with
**16/16** clues preserved and 9/16 exact matches to a reference solution
(exact match is not required — a clue set can admit multiple completions).

## What this changes

Priority 0 of the revisit list is now **resolved**: NCM proper is not
invalidated by our collapse. A corrected tokenizer recipe (k-means init and/or
dead-code restart, pad-excluded gates, and a realistic update budget) is worth
one more CPU-only attempt before deciding to retire the hypothesis. The
composition-lane result (+0.4167 median advantage, strict contracts, zero
guard violations) remains the pragmatic positive finding and is unchanged.
