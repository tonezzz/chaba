# Supervised block-identity tokenizer — both gates FAIL, verdict stop

Card **OPS-1325**. Pre-registered gates: pad-excluded reconstruction >= 0.50
and codebook usage >= 5 mean unique codes with >= 6 multi-code levels.

## Result

| metric | value | gate |
|---|---|---|
| pad-excluded reconstruction | **0.20013** | FAIL (floor 0.50) |
| mean unique codes per level | **1.000** | FAIL (floor 5) |
| levels with >1 code | **0 of 12** | FAIL (floor 6) |

Training 400 updates / batch 64, CPU. Reconstruction loss fell to ~0.66 but
the auxiliary role cross-entropy stayed **exactly 4.8654** from step 0 through
step 399 — `ln(128)`, i.e. a uniform distribution over the level-0 codebook.
The role supervision never reduced loss, so the codes never became
block-identity bearing; all 12 codebooks still collapsed to one code.

## Interpretation

This implementation did not work: the soft-assignment auxiliary term produced
no gradient signal that separated roles (constant CE at the uniform baseline),
despite the reconstruction objective learning. Possible causes include the
assignment/temperature formulation or detach interactions in the upstream
quantizer — but per the pre-registered rule there is **no retune after a
failed gate**. This is not evidence that supervised codes are impossible; it
is a failed attempt of this particular formulation.

No adoption, no paid spend, no GPU. Earlier conclusions unchanged: NCM proper
is not validated; the composition lane remains the positive finding.
