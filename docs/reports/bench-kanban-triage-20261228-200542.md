# Kanban triage lane benchmark

- frozen_at: 2026-12-28T20:02:06+07:00  |  cards: 26  |  gold_window: 10  |  visible_comms: 5
- lane contract: read-only `get_card` -> `{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`
- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` and acceptable latency/tokens, else L0 stays.

| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| l0 | 1.00 | 0.462 | 0.462 | 0.647 | 0.462 | 0.923 | 0.00 | 0.00 | 0 | 0 | 0 |
| clawbot | 0.00 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 0.06 | 0.25 | 0 | 0 | 26 |
| flash-lite | 1.00 | 0.462 | 0.462 | 0.701 | 0.462 | 0.462 | 3.20 | 6.51 | 44802 | 3929 | 0 |
