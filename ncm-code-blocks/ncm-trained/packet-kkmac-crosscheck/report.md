# KK-Mac cross-check — gate PASS, with a baseline-caveat

Card **OPS-1325**. Ran alongside the slower tony-dell scaled run. Pre-
registration written before calls: lane advantage >= +0.10, zero guard.
Baseline: qwen3:8b on KK-Mac Studio (JSON mode, ~5s/call).

## Result

| rep (seed) | lane pass | glue pass | advantage |
|---|---|---|---|
| 42 | 0.8333 | 0.0000 | +0.8333 |
| 7 | 0.8333 | 0.0000 | +0.8333 |
| 13 | 0.8333 | 0.0000 | +0.8333 |

Median advantage **+0.8333** ≥ +0.10 → gate PASS, verdict `watch`. Runtime
~212s for 36 glue calls plus 36 JevOS choices — roughly 5–10× faster than the
tony-dell arm.

## Why the glue arm scored 0

This is **not** an empty-output artifact. A direct check of five blocks showed
qwen3:8b returns parseable JSON but usually emits only `consume:` tokens and
omits `produce:` (bench 0, embeds 0, render 2, vo 0, scout 0). The deterministic
compat gate requires a produce token, so those skeletons fail. A first attempt
at this cross-check did have a real harness bug (`urllib.request` import), was
detected, fixed and fully re-run before this result.

## Interpretation

The lane's advantage here partly reflects a baseline that does not follow the
output contract — not proof of superiority over a well-prompted LLM. KK-Mac is
clearly the faster host for future runs; a fair baseline would need a stricter
prompt/output contract before drawing a strong conclusion. No adoption, paid
spend or GPU.
