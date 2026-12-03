# Anti-collapse tokenizer v2 — both gates FAIL, verdict stop

Card **OPS-1325**. Gates declared before training: pad-excluded reconstruction
>= 0.50 and codebook usage >= 5 mean unique codes with >= 6 multi-code levels.

## Result

| metric | value | gate |
|---|---|---|
| pad-excluded reconstruction | **0.000** | FAIL (floor 0.50) |
| mean unique codes per level | **1.000** | FAIL (floor 5) |
| levels with >1 code | **0 of 12** | FAIL (floor 6) |
| overall accuracy | 0.76773 | pad-inflated, not meaningful |
| pad fraction | 0.7677 | — |

Training ran 600 updates / batch 64 in 1177s on CPU. Loss plateaued at ~2.09
from step 50; the initial VQ spike (182) resolved, but no useful codes emerged.

## Interpretation

Disabling the quantization-residual path made matters worse: the tokenizer
collapsed to a **single code at every level** and reconstructed only padding
(pad-excluded accuracy 0.0). Combined with the earlier finding that Sudoku and
pack tokenizers both collapsed, this suggests the collapse is intrinsic to the
current training recipe/scale, not fixable by these parameter tweaks.

Per the pre-registered rule there is no retune after failure. No adoption,
no paid spend, no GPU. Any further tokenizer work would be a new experiment
with a different approach (e.g., explicitly supervised block-identity codes,
a much larger corpus, or a different quantizer objective), not another
variation of these settings.
