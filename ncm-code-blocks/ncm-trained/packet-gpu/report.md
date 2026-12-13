# Free local GTX 1650 NCM tokenizer run — both gates FAIL, verdict stop

Card **OPS-1325**. Tony chose reopening NCM with free local GPU approval.
Pre-registration written on the remote host before training: pad-excluded
reconstruction >= 0.50 and codebook usage >= 5 mean unique codes with >= 6
multi-code levels, wall-time cap 2h.

## Result

| metric | value | gate |
|---|---|---|
| pad-excluded reconstruction | **0.20013** | FAIL (floor 0.50) |
| mean unique codes per level | **1.000** | FAIL (floor 5) |
| levels with >1 code | **0 of 12** | FAIL (floor 6) |
| overall accuracy | 0.04648 | — |

Training: 400 updates / batch 8 on `tony-omen`'s GTX 1650 (CUDA torch from the
`open-jev` venv), **32s of training**, 54.6s total. Loss ~1.19–1.53; the
`codes/level=0,...` log field stayed zero and the direct post-training check
confirmed all 12 codebooks collapsed to one code.

## Interpretation

GPU speed does not fix the collapse — 400 GPU updates in 32s produced the same
single-code representation as the slow CPU runs. This rules out "not enough
wall-clock training" as the explanation and strengthens the conclusion that
the tokenizer objective/config, not the hardware or budget, is the blocker.
Per the pre-registered rule there is no retune. No paid spend.

## Operational notes

Three launch fixes were needed before any training: `setsid` argument order,
`NCM_PY` not being inherited by the child process, and the config's absolute
data path pointing at this machine. `omegaconf`, `hydra-core` and `numpy`
were added to the shared `open-jev` CUDA venv (pure-Python deps, no service
restart). Remote work lives under `/home/tony/ncm-gpu`; packet copied back here.
