# Unseen-gold-record test of the composition lane (pre-registered, not yet run)

Card: OPS-1325. Registered 2026-11-30. **No provider calls, no key, $0 spend.**
This is a new measurement with its own gates. Earlier packets are not edited.

## Question

The lane is a supervised role-conditioned model; 30 of the 36 published task
gold records come from its training split, while both LLM arms are zero-shot.
Does the lane's advantage survive when the gold is a real record of the same
role that the model was never trained on?

## Design

The training script split records by `index % 7`: train uses `!= 0`, held-out
uses `== 0`. The saved model and tensor data are used **unchanged** — no
retraining. For each role, take the first held-out record (lowest index) as an
alternative gold; score all three arms against it on cells whose role has one.
This covers 26 of 36 cells across 6 roles. The other 10 cells stay in the
control only.

Why not retrain: the saved train tensors came from a process with an unknown
`PYTHONHASHSEED`; variant generation iterates a set, so no seed in 0..80
reproduces the saved ids. Removing rows by token-set signature would delete up
to 663 rows for roles with overlapping token sets. Re-scoring against genuinely
held-out records tests the same leakage question without touching the model.

## Frozen

Task list, seeds `[42,7,13]`, recorded JevOS choices, recorded glue outputs,
lane model and `lane_tokens()`, and the **original** `parse_strict()` /
`glue_tokens()` / `score()` (not the normalized verifier) are all unchanged.
The control gold rule is exactly `composition_lane.load_model()`'s first record
per role; it must reproduce 0.6389 / 0.2222 / 0.1389 per rep before any gate is
claimed.

## Gates

Control reproduction; on 26 unseen-gold cells, median advantage >= 0.10 against
both glue arms, lane rate >= 0.50, frontier rate >= 0.30; zero guard violations;
coverage >= 0.90; clean replay (0 calls, 0 mismatches); $0 spend. All must pass
to claim the advantage survives. Any provider call aborts the run.
