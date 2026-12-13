# Scaled Variant B lane (30 packs x 3 reps) — gate PASS, verdict watch

Card **OPS-1325**. Gate declared before calls: median advantage over recorded
fresh LLM glue >= +0.10 with zero guard violations.

| rep | lane pass | glue pass | advantage | guard |
|---|---|---|---|---|
| 42 | 0.6333 | 0.1333 | +0.5000 | 0 |
| 7 | 0.6333 | 0.1000 | +0.5333 | 0 |
| 13 | 0.6333 | 0.1000 | +0.5333 | 0 |

Median advantage **+0.5333** → gate PASS. Runtime 3,306s (~55 min), dominated
by 90 fresh qwen2.5:7b glue calls on tony-dell.

## Interpretation

Scaling from 12 to 30 real packs reduced both arms' pass rates (lane 0.833 →
0.633, glue 0.500 → 0.10) but the lane's advantage remains large and stable
across all three reps. The harder pack mix includes roles like `probe`, `misc`
and `preview` that the role-conditioned generator handles poorly; the glue
baseline handles almost none of them.

Caveats unchanged: not NCM (no VQ tokenizer), small local baseline model,
oracle-style gold-token fidelity. No adoption, paid spend or GPU.
