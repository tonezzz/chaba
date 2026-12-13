# End-to-end Variant B lane (no VQ tokenizer) — gate PASS, verdict watch

Card **OPS-1325**. Gate declared before any provider calls: lane verifier pass
rate >= recorded LLM glue + 0.10 with zero authority-guard violations.

## Lane

1. **Block choice** — live JevOS v5 on idc03:8017, 12/12 Choice calls
   succeeded, each with confidence, over a shortlist per task.
2. **Detail generation** — saved supervised role-conditioned generator predicts
   all 81 detail tokens in one pass from the chosen block role.
3. **Deterministic compat** — skeleton must contain a produce token and a need
   token; forbidden authority keys are rejected.
4. **Baseline** — recorded `qwen2.5:7b` glue outputs from the alternate-host
   run (`live-alt.json`), same 12 tasks, same verifier.

## Result

| arm | verifier pass rate | mean fidelity |
|---|---|---|
| Variant B lane (JevOS + role-conditioned detail + compat) | **0.8333** | 0.8742 |
| LLM glue baseline (recorded qwen2.5:7b) | 0.5000 | — |

Advantage **+0.3333** (floor +0.10), guard violations **0** → gate PASS.

## Honest caveats

- This is **not NCM**: no multiscale tokenizer, nested dropout or next-concept
  transformer — those were abandoned after codebook collapse. It tests the
  *composition* premise (choose block, generate detail), not the architecture.
- The baseline is a small local model's recorded output, not a frontier LLM;
  the advantage may reflect that, as in earlier phases.
- Exploratory only. No adoption, production route, paid spend or GPU.
