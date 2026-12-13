# Best-of-k + adaptive depth (stable copy)

- inputs: pinned local qwen3:0.6b glue + local denoiser variants
- oracle caveat: verifier selects against gold levels; both arms get the same k

| arm | pass rate | fidelity | L1 | L2 | L3 |
| --- | --- | --- | --- | --- | --- |
| A glue k=1 | 0.0 | 0.4109 | 0.5028 | 0.2167 | 0.5133 |
| A glue k=3 | 0.0 | 0.4109 | 0.5028 | 0.2167 | 0.5133 |
| B detail k=1 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| B detail k=3 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

- Δ(B−A) k=1: 1.0 (Phase B recorded +1.000)
- Δ(B−A) k=3: 1.0
- adaptive L1 accept: 5/5

