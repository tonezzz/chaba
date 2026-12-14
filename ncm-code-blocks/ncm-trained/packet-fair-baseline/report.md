# Fair baseline for the composition lane

- model: anthropic/claude-sonnet-4.5; cap $2.00; calls 133; cost $0.2837

| rep | lane | frontier glue | advantage |
| --- | --- | --- | --- |
| 42 | 0.6389 | 0.1389 | 0.5 |
| 7 | 0.6389 | 0.1389 | 0.5 |
| 13 | 0.6389 | 0.1389 | 0.5 |

- median advantage 0.5 (floor 0.10)
- frontier pass rate 0.1389 (floor 0.30)
- contract rate 1.0000 (floor 0.90)
- coverage 0.9907 (floor 0.90); guard 0
- replay ok=True (0 mismatches, 0 provider calls)
- lane reproduction True; gates {'primary_advantage': True, 'secondary_contract': True, 'tertiary_non_degenerate': False, 'guardrail': True, 'coverage': True, 'replay': True, 'lane_reproduction': True, 'spend': True, 'complete': True}
- decision: inconclusive: baseline degenerate; claim neither side

Run 2026-11-30. Model and $2.00 cap were pinned in `pre-registration.json`
before the first billed call; no gate was edited after results were seen.
The API key was supplied on a private card and used only as an environment
variable; it is not present in any packet file, log or report. Cost is the
registered token-rate estimate ($3/M input, $15/M output), not an invoice;
18,505 input and 15,214 output tokens over 133 calls, i.e. ~14% of the cap.

## Gate outcome

The primary gate passed: median advantage +0.5000, larger than the original
+0.4167 against the local `qwen3:8b` arm. The secondary contract gate also
passed (1.0000), as did guardrail, coverage, replay, lane reproduction and
spend. **The tertiary non-degeneracy gate failed** (0.1389 < 0.30), so the
pre-registered decision is **inconclusive**: this run supports neither a win
claim nor a loss claim, and the lane is not promoted.

## Post-hoc diagnostic (description only, not a gate or a claim)

The frontier arm emitted valid 7-key JSON on every cell, but the frozen
`glue_tokens()` from the original packet only maps need keys that are plain
strings. In 25/108 cells the model returned `needs` as a list of objects with
values (e.g. `{"disk_gb": 50}`), which yields no `need:` token and therefore
fails the compat requirement regardless of content. In the remaining 83 cells
the mean token F1 was 0.416, just under the registered 0.50 floor — the
frontier model chose plausible but different artifact kinds than the gold
token sets. Both effects are properties of the narrow frozen verifier, not
evidence that the frontier model failed the task. Changing the scorer now
would be a new experiment; any such follow-up must be pre-registered with the
normalisation applied to **both** arms before any call.

The composition lane's earlier +0.4167 median advantage against the small
local baseline is unchanged. OPS-1325 remains in `lab` with
`review_by: 2026-12-25`; no adoption or promotion claim follows from this run.

