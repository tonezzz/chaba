# Kanban triage lane benchmark

- frozen_at: 2026-12-28T20:02:06+07:00  |  cards: 25  |  gold_window: 10  |  visible_comms: 5
- lane contract: read-only `get_card` -> `{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`
- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` and acceptable latency/tokens, else L0 stays.

| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| l0 | 1.00 | 0.480 | 0.480 | 0.673 | 0.480 | 0.000 | 0.00 | 0.00 | 0 | 0 | 0 |
| flash-lite | 1.00 | 0.480 | 0.480 | 0.688 | 0.480 | 0.080 | 2.65 | 11.07 | 43212 | 3692 | 0 |
