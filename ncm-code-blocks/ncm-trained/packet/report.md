# Real CPU-trained NCM toy — Stage 1 gate FAILED

Card **OPS-1325**. Pre-registered gate: held-out-style VQ-VAE reconstruction
token accuracy >= 0.50; failure stops the generator stage.

## What ran

- Self-contained venv with `torch 2.15.0+cpu`, `omegaconf 2.3.1`, `hydra-core`,
  `numpy`; tracked `ncmthai/` trainers and `ncm-upstream/` model code copied
  into this stable workspace.
- `sudoku_data`: 3000 boards @ 40 clues, 200 held-out (seed 1).
- Stage 1: real multiscale residual VQ-VAE (14.90M params), 120 updates at
  batch 32, CPU, ~302s. Loss fell from ~3.29 to ~1.46 (CE 1.4422).
- Reconstruction accuracy on 200 boards: **0.29702 < 0.50** → gate FAIL.
  Generator was **not** trained, per the pre-registered rule.

## Honest reading

This is the first attempt at an actually trained NCM component here, and it
did not clear the smoke gate. At this tiny budget the tokenizer learns the
token distribution but not exact reconstruction — earlier tracked runs used
250+ updates on 12k boards to reach ~96% reconstruction. That difference is a
budget/data observation, not permission to retune after a failed gate: the
declared decision is **stop**.

A measurement fix was applied before the decision: the first inline eval
subprocess emitted no stdout and defaulted accuracy to 0.0; `eval_recon.py`
measured 0.29702 on the same checkpoint. The verdict is unchanged.

## Artifacts

- `configs/ncm-smoke.yaml`, `data/sudoku_train.pt`, held-out pickles.
- `runs/ncm-smoke/tokenizer.pt`.
- `packet/results.json`, `eval_recon.py`.

No paid spend, no GPU. No adoption follows.
