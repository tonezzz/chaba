# Alternate-host rerun (jevos + tony-dell)

- Choice: `http://idc02:8777/v1/systemone` · glue: `qwen2.5:7b-instruct` @ tony-dell
- 0 paid spend, no GPU

| arm | pass | fidelity | L1 | L2 | L3 |
| --- | --- | --- | --- | --- | --- |
| A glue k=1 | 0.0 | 0.52 | 0.5835 | 0.3721 | 0.6043 |
| A glue k=3 | 0.0 | 0.5323 | 0.5835 | 0.3916 | 0.6216 |
| B detail k=1 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| B detail k=3 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

- Δ k1=1.0, Δ k3=1.0
- tasks analysed: 11

