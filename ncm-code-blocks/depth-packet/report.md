# Depth ablation (local, no provider)

- 71 packs, 57 detail tokens, 0 provider calls, $0 spend

| depth | token-set F1 | group sizes |
| --- | --- | --- |
| 1 groups | 0.66 | [57] |
| 2 groups | 0.6538 | [26, 31] |
| 4 groups | 0.6665 | [4, 16, 6, 31] |

## Per-group F1

| group | 1 | 2 | 4 |
| --- | --- | --- | --- |
| need | 0.7556 | 0.7556 | 0.7556 |
| consume | 0.6757 | 0.6757 | 0.685 |
| produce | 0.6757 | 0.6757 | 0.685 |
| schema | 0.6751 | 0.6751 | 0.7025 |
| timeout | 0.6479 | 0.5634 | 0.5775 |
| value | 0.569 | 0.5488 | 0.577 |
| count | 0.5094 | 0.5446 | 0.569 |

## Caveats

- role given under Variant B
- group-conditional ridge with exposure bias
- toy — not NCM quality
- no provider/GPU/paid spend

