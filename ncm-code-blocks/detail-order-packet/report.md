# Next-detail ordering toy (local)

- 71 packs, 57 tokens, 0 provider calls, $0 spend

| order | token-set F1 | first-token hit |
| --- | --- | --- |
| learned (resolution proxy) | 0.6159 | 0.4366 |
| fixed (L1→L2→L3→content) | 0.6106 | 0.7324 |

## Per-group F1

| group | learned | fixed |
| --- | --- | --- |
| need | 0.8066 | 0.812 |
| consume | 0.6146 | 0.6146 |
| produce | 0.6146 | 0.6146 |
| schema | 0.6955 | 0.7136 |
| timeout | 0.4366 | 0.0 |
| value | 0.5024 | 0.5024 |
| count | 0.3662 | 0.3662 |

## Order heads

- learned: ['timeout:long', 'timeout_exact:3600', 'schema:venv', 'schema:novenv', 'timeout:medium', 'need:egress_only_ok', 'need:gpu_gb', 'consume:report', 'produce:report', 'value:disk_gb=0-10', 'count:artifacts=2', 'timeout:short']
- fixed: ['need:egress_only_ok', 'need:gpu_gb', 'need:ram_gb', 'need:disk_gb', 'consume:report', 'consume:out', 'consume:shots', 'consume:vo', 'consume:embeds', 'consume:bench', 'consume:final', 'consume:candidates']

## Caveats

- Toy prefix-conditioned Bernoulli model, not NCM
- learned order uses role-predictability as a resolution proxy
- sequential generation still cascades errors
- no provider call, GPU or paid spend

