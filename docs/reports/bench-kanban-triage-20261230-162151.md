# Kanban triage lane benchmark

- frozen_at: 2026-12-30T20:46:25+07:00  |  cards: 25  |  gold_window: 10  |  visible_comms: 5
- lane contract: read-only `get_card` -> `{blocker_classes, primary_actionable, recommended_action, evidence, confidence}`
- AQ gate: beat `l0` primary macro-F1 with `unsafe_rate == 0` and acceptable latency/tokens, else L0 stays.

- clean-run streaks (consecutive runs beating l0 macro-F1 with unsafe_rate==0): hermes3-8b=0

| lane | valid | primary_acc | macro_F1 | multi_F1 | evidence | unsafe | p50_s | p95_s | tok_in | tok_out | err |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| l0 | 1.00 | 0.920 | 0.920 | 0.983 | 0.960 | 0.000 | 0.00 | 0.00 | 0 | 0 | 0 |
| hermes3-8b | 0.68 | 0.040 | 0.040 | 0.040 | 0.040 | 0.880 | 17.06 | 18.93 | 52398 | 16330 | 0 |
