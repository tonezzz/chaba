# OPS-1325 Choice rerun via supervised JevOS

- Choice: JevOS v5 (systemd unit on idc03:8017), 12 live calls
- Glue: reused recorded qwen2.5:7b on tony-dell; $0 spend

| arm | pass | fidelity | L1 | L2 | L3 |
| --- | --- | --- | --- | --- | --- |
| A glue k=1 | 0.0 | 0.52 | 0.5835 | 0.3721 | 0.6043 |
| A glue k=3 | 0.0 | 0.5323 | 0.5835 | 0.3916 | 0.6216 |
| B detail k=1 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| B detail k=3 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

- Δ k1=1.0, Δ k3=1.0
- tasks analysed: 11

