# DevJev P1 run 13 pre-registration (self-supervised encoder)

**Status:** PRE-REGISTERED before the run. No run-13 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 after run 12 (`p1v12/results.json`: block 0.6271, all gates
pass, verdict `watch`; McNemar vs run 9 p=0.0759, not significant). Runs 1-12
are NOT retuned or re-scored. The child-session dispatch of this run failed
(model endpoint unreachable), so it is executed in the lead session.

## Why run 13

Head changes are exhausted (MLP vs LightGBM p=0.8546; ensemble +0.023, not
significant). The agreed next lever is the encoder: today it is a frozen
hashed bag-of-tokens (4096-d, no learned representation). This run tests
whether a self-supervised pretrained encoder over the pack text beats it.

## One declared change vs run 9

**Encoder only:** a denoising autoencoder 4096 -> 256 (ReLU) -> 4096 is
pretrained on the **train-split examples only** (the `split == "train"` rows
under salt `devjev-p1-cv-20261205`; val and test packs are never seen, so the
held-out evaluation stays clean). Declared settings, fixed before the run:

- masking: 15% of input entries set to 0 per epoch, drawn with
  `torch.Generator().manual_seed(42)`; full-batch AdamW, lr 0.01, wd 0.001,
  200 epochs, MSE on the active entries; seed 42.
- the frozen encoder = `ReLU(hidden)` (256-d); heads consume 256-d features
  instead of 4096-d (`BlockHead(n_out, n_in=256)`; parameter heads
  `n_in = 256 + n_blocks`). Head architecture, hyperparameters, seeds,
  isotonic calibration on inner-val, folds, dataset v4, assemble step,
  control and gates are identical to run 9. ECE is the corrected top-1
  measurement.

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Pre-declared reading

McNemar against run 9's saved predictions (same folds and gold):
- significant improvement (p <= 0.05): the encoder is the lever; next is
  scaling the SSL corpus.
- no significant difference: the hashed encoder is not the bottleneck
  either; record the honest negative and stop the encoder line.

## Artifacts (`p1v13/`)

Same set as run 9 plus `ssl.json` (encoder config, train-only pack list,
loss first/final).

## Unit

`devjev-code-block-assemble` `v0r13-ssl-encoder`. No capability claim without
all gates; no promotion without human review.
