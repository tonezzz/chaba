# Normalized rescore of both arms (pre-registered, not yet run)

Card: OPS-1325. Registered 2026-11-30. **No provider calls, no key, no spend.**
This is a new measurement with its own gates; the two earlier packets are not
edited and their published outcomes stand as recorded.

## Why

The frontiert baseline was scored 0.1389 under a verifier that accepted `needs`
only as plain strings. It emitted valid 7-key contracts, but 25/108 cells gave
`needs` as objects, which produced no `need:` token and therefore failed compat
by construction. This packet tests whether the +0.50 median advantage survives
a symmetric verifier that accepts both shapes.

## Fixed normalization

The only change is how `needs` is flattened into tokens, and it is applied to
**both** LLM glue arms:

- a dict element contributes its keys that are in `NEEDS`;
- a string element contributes itself if it is in `NEEDS`;
- a list is traversed recursively;
- output tokens are sorted `need:<key>`, without deduplication.

`consumes`, `produces`, `venv`, `prep`, `run`, `timeout`, `score()`, the F1
floor of 0.50, the compat requirement and the FORBIDDEN authority keys are
all unchanged. No synonym mapping and no post-hoc tuning. The lane arm already
emits flat tokens, so flattening is a no-op for it.

## Inputs (all already recorded)

- `packet-composition/live.json` — lane predictions and local glue responses;
- `packet-fair-baseline/live.json` — frontier glue responses;
- `runs/rolecond/model.pt` — unchanged lane model.

No network, no provider client, no credentials. Rescore twice from the same
recordings and require identical output.

## Gates and decisions

Primary median advantage >= 0.10; frontier contract >= 0.90; frontier pass
>= 0.30; zero guard violations; JevOS coverage >= 0.90; clean replay; lane
pass rates exactly 0.6389 per rep; earlier result files byte-identical; zero
calls and zero spend. All must pass to claim the advantage survives.

If the lane rate moves at all, the normalizer is void. If the frontier arm is
still below 0.30, the result stays inconclusive. No model or prompt changes
are in scope, and no promotion claim follows merely from a passing gate.
