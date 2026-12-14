# Hardened composition lane

- tasks=36, reps=3, provider seconds=1098.7

| rep | lane | glue | advantage |
| --- | --- | --- | --- |
| 42 | 0.6389 | 0.2222 | 0.4167 |
| 7 | 0.6389 | 0.2222 | 0.4167 |
| 13 | 0.6389 | 0.2222 | 0.4167 |

- median advantage 0.4167 (floor 0.1)
- coverage 0.9907 (floor 0.9)
- contract rate 1.0000 (floor 0.9)
- guard 0, replay ok=True
- verdict watch

## Pack assembly integration

The lane now emits deterministic, non-executing `pack.yml` skeletons for all
108 cells (`packet-composition/packs/`) plus a single-task CLI
(`assemble_one.py`). Schema gate: **69 valid / 39 invalid** (invalid = empty
artifacts), acceptance rate **0.6389** — exactly the lane verifier pass rate.
Invalid skeletons are filtered, not silently published. Need values are
placeholders; no pack code is executed.

