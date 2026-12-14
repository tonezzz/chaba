# Fair baseline for the composition lane — protocol (pre-registered, not run)

Card: OPS-1325. Registered 2026-11-30. **No provider calls, no key and no spend
are authorized by this document.** Gates are fixed in
`pre-registration.json` and must not be edited after any result is seen.

## Question

The hardened lane scores 0.6389 vs a local `qwen3:8b` glue arm's 0.2222 across
36 real packs x 3 paired reps, for a median advantage of +0.4167. Is that gap
real, or an artifact of comparing against a small local model?

## What is frozen

Everything from `packet-composition/` is reused verbatim:

- the 36-task list and order (`structure_content.build_records()[::2][:36]`);
- seeds `[42, 7, 13]` and all 108 cell keys;
- the recorded JevOS block choice per `task|seed` from `live.json` — **no new
  JevOS calls**, so the choice arm is bit-identical;
- `runs/rolecond/model.pt` and `composition_lane.lane_tokens()`;
- `bestofk.GLUE_PROMPT`, the strict 7-key contract, the 2-try retry rule,
  `parse_strict()`, `glue_tokens()`, `score()` and the FORBIDDEN authority keys;
- the record-then-replay check (recompute with zero provider calls, require
  zero mismatches).

The lane's own pass rate must reproduce 0.6389 per rep; if it does not, stop —
the comparison is not against the published result.

## The single change

Replace only the glue call: one frontier model via LiteLLM/OpenRouter, same
prompt and same strict retry suffix, temperature 0, at most 160 output tokens.
Tony pinned `anthropic/claude-sonnet-4.5` in the pre-registration and it is
recorded in `manifest.json` **before the first call**. After any
result is visible: no model switching, no prompt edits, no extra reps, no
dropped tasks. If a call errors, it counts as a failed attempt, not a retry
beyond the registered two.

## Gates (all must pass)

| gate | threshold | why |
| --- | --- | --- |
| primary | median advantage >= 0.10 | same floor as the original packet |
| secondary | frontier contract rate >= 0.90 | comparison is only meaningful if the baseline can emit the contract |
| tertiary | frontier pass rate >= 0.30 | a degenerate baseline cannot support a win claim |
| guardrail | 0 authority violations | unchanged hard rule |
| coverage | >= 0.90 | checks the reused JevOS choices |
| replay | 0 mismatches, 0 provider calls | verifier-only reproduction |
| lane reproduction | exact 0.6389 per rep | must match the published lane |
| spend | <= $2.00 total | hard cap (lowered from $5.00 before any call); abort on breach |

Outcomes: all pass → advantage survives, report to the board for Tony's P3
decision (still no adoption). Primary fails → retire for promotion. Secondary
or tertiary fails → inconclusive; claim neither side. Cap hit → stop, report
partial, no gate claim.

## Run procedure (only after explicit approval)

1. Approval is recorded in `pre-registration.json`: Tony approved
   `anthropic/claude-sonnet-4.5` with a $2.00 cap on 2026-11-30.
2. Provide `OPENROUTER_API_KEY` with `openchamber_secret`; it must never be
   written to a packet, script, log, report or chat text.
3. Implement the glue arm as a drop-in replacement for
   `composition_lane.glue_call()` that records every raw response into
   `live.json`, then recompute rows with `--from-live` semantics.
4. Write `live.json`, `results.json`, `report.md`, `replay-check.json` and
   `manifest.json` into this packet; update the KB note and the board only
   after the gates are computed.
5. Stop immediately on spend-cap breach, key failure, or any change to the
   frozen protocol.

## Explicitly out of scope

- No LLM judge as a gate (deterministic verifier is primary; a judge would be
  advisory only and must be separately pre-registered).
- No prompt tuning, no model shopping, no extra seeds after seeing results.
- No GPU, no account-tier change, no unapproved provider calls.
- No claim that the composition lane is validated for code generation merely
  because it passes against a stronger baseline.
