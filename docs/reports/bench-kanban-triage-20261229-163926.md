# Kanban triage lane benchmark

- frozen_at: 2026-12-29T08:38:02+07:00  |  cards: 16  |  gold_window: 10  |  visible_comms: 5
- lane contract: read-only `get_card` -> `{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`
- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` and acceptable latency/tokens, else L0 stays.

| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| l0 | 1.00 | 0.688 | 0.688 | 0.912 | 0.688 | 0.000 | 0.00 | 0.00 | 0 | 0 | 0 |
| clawbot | 0.56 | 0.438 | 0.438 | 0.406 | 0.438 | 0.438 | 10.76 | 41.32 | 24745 | 10238 | 7 |
| flash-lite | 1.00 | 0.562 | 0.562 | 0.884 | 0.562 | 0.000 | 3.21 | 9.20 | 34955 | 2308 | 0 |
