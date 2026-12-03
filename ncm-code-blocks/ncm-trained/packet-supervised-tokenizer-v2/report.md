# Supervised tokenizer v2 (cosine fix) — early-stopped, verdict stop

Card **OPS-1325**. New pre-registration after diagnosing the first attempt's
flat CE: raw squared-distance softmax had a codebook whose norms exploded
(std 1784), pinning assignments to one code (CE = ln(128) = 4.865). v2 uses
L2-normalized cosine logits with tau=0.1.

Pre-registered gates: role CE < 4.0 at step 400; early stop if CE > 4.5 at
step 100; pad-excluded recon >= 0.50; mean unique codes >= 5 with >= 6
multi-code levels.

## Result

- step 0: loss 134.50, recon 5.02, VQ 124.63, role CE **4.8504**
- step 100: loss 5.83, recon 0.61, VQ 0.48, role CE **4.7422**
- CE at step 100 is above the pre-registered 4.5 early-stop floor → training
  stopped at step 100; no step-400 CE exists.
- Final gates: CE pass **False** (early stop), pad-excluded recon **0.31214**
  FAIL, mean unique codes **1.167**, multi-code levels **0 of 12** FAIL.

Verdict **stop**. The normalization fix gave a tiny CE decrease (4.850 →
4.742) but the role signal still barely trained. No retune after the gate;
no paid spend or GPU. NCM proper remains unvalidated; the composition lane
remains the only positive finding.
