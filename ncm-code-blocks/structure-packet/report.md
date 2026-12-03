# Structure/content split toy (local, ChainCoder-style)

- 71 real packs; vocab structure=53, content=28
- 0 provider calls, $0 spend

| model | structure F1 | content F1 |
| --- | --- | --- |
| single-stage (all bits) | 0.7743 | 0.5404 |
| two-stage (outline → details) | 0.8707 | 0.5087 |

## Top structure tokens (corpus sweep)

- need:disk_gb (70)
- schema:prep (56)
- produce:out (53)
- consume:out (53)
- need:egress_only_ok (52)
- schema:novenv (51)
- schema:run (45)
- need:gpu_gb (43)
- produce:report (36)
- consume:report (36)

## Caveats

- Toy linear denoisers, not trained NCM
- content bits are coarse quantizations, not literal paths
- structure/content split is hand-designed from YAML, not AST
- no provider call, GPU or paid spend

