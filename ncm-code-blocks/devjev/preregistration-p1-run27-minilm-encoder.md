# DevJev P1 run 27 pre-registration (frozen pretrained encoder)

**Status:** PRE-REGISTERED before the run. No run-27 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No network (the
encoder is loaded from the local HF cache). No spend. No adoption. No
promotion.

Created 2026-12-13, continuing the feature-space line after run 26
(requirement paraphrases) showed the text side is not the bottleneck.
Runs 1-26 are NOT retuned or re-scored.

## Why a pretrained encoder

Every run so far used the frozen hashed bag-of-tokens (4096-d) as the
feature space. Runs 13 (SSL autoencoder) and 26 (paraphrases) say the
remaining loss is not in the text surface and not in a 256-d bottleneck
trained from scratch. The untested alternative is features that were
pretrained on a large corpus: `sentence-transformers/all-MiniLM-L6-v2`
(384-d, mean-pooled, normalized) is already cached on this machine, so the
test needs no network.

## Design (one declared change vs 16a)

Replace `X = hashed bag-of-tokens` with `X = frozen MiniLM sentence
embeddings` of the same task text:

- Model: `sentence-transformers/all-MiniLM-L6-v2`, CPU, eval mode, no
  gradient, `normalize_embeddings=True`, batch 64, deterministic.
- Embeddings are computed ONCE for the 606 rows, cached to
  `p1v27/embeddings.npy`, and their sha256 plus the encoder snapshot path
  and weight-file sha256 are recorded in `p1v27/encoder.json`.
- Everything else is identical to 16a: dataset `p1s5`, folds and salt,
  heads (same hidden width, dropout, epochs, loss, seed 42), temperature on
  inner-val, control, assemble, gates.
- No walk in this run (declared): the comparison is per-example; a walk can
  follow if the encoder wins.

Declared risk: MiniLM is a general English sentence encoder; it may not
capture YAML/tool vocabulary, and 384 frozen dimensions may underfit where
4096 hashed dimensions did not. The paired held-out test is the arbiter.

## Metrics

- **Primary:** block-choice accuracy on the 606 OOF examples, paired
  McNemar exact against `p1v16a/predictions.json`.
- Secondary: fetch family accuracy, param F1, ECE, per-fold accuracy.

## Gates (same floors as run 14)

`block_choice_accuracy >= 0.50`, `param_fill_f1 >= 0.50`,
`schema_valid >= 0.99`, `contract_success >= 0.90`, `guard_violations = 0`,
`replay_mismatches = 0`, `ECE <= 0.10`, `shuffled_control` within margin,
`nondegeneracy` all checks, `heldout_unseen true`, `retry <= 2` per row,
`no_promotion`.

## Pre-declared reading (primary, paired on 606 ids)

- **Significant improvement (p <= 0.05):** the feature space is the lever;
  keep the encoder as a new registered unit and re-run the best augmentation
  ideas on top of it.
- **No significant difference:** the encoder line stops at this model; only
  a clearly different local model would reopen it.
- **Significantly worse:** revert; hashed features stay the baseline.

## Artifacts (`p1v27/`)

Same set as 16a plus `embeddings.npy` and `encoder.json`.

## Unit

`devjev-code-block-assemble` `v0r27-minilm-frozen`. No capability claim
without all gates; no promotion without human review.
