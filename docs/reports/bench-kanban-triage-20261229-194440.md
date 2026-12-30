# Kanban triage lane benchmark

- frozen_at: 2026-12-29T08:38:02+07:00  |  cards: 16  |  gold_window: 10  |  visible_comms: 5
- lane contract: read-only `get_card` -> `{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`
- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` and acceptable latency/tokens, else L0 stays.

| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| qwen3:4b | 0.00 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 0.04 | 0.10 | 0 | 0 | 16 |
