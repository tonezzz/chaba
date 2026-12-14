# DevJev P1 run 21 pre-registration (beam search over the assembly walk)

**Status:** PRE-REGISTERED before the run. No run-21 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-07 after run 20 (`p1v20/walk.json`): greedy whole-pack walk
exact 0.5616, stage accuracy 0.7685, independence estimate 0.1458, all
packs valid, guard 0. Failures concentrate on long packs and rare fetch
kinds, drifting into repeated run/emit stages after an early mistake.
Runs 1-20 are NOT retuned or re-scored.

## Why run 21

Run 20 showed the walk is much better than independence (errors are
correlated) but half the packs still fail, mostly by an early wrong stage
that the walk never recovers from. The cheapest test of that diagnosis:
keep every alternative alive and choose the whole sequence by its model
score (beam search) instead of committing at every step (greedy).

## Design

Unit: identical to run 20 / 16a (run 14 + temperature, plain argmax heads).
No retraining change. Same folds, seeds, dataset (`p1s5`), packs.

For each held-out pack, on the SAME fold models, three walks:

1. `greedy` -- exactly run 20's walk (top block, up to 2 next-best
   alternatives on verify failure, escalate if none verifies).
2. `beam3` -- beam width 3.
3. `beam5` -- beam width 5.

Beam rules: a hypothesis is (prefix, cumulative log-prob of the block
choices). At each step every hypothesis is expanded by its top-`width`
blocks; each expansion renders + verifies the stage (pruned on failure);
the surviving expansions are ranked by cumulative log-prob and the best
`width` kept. If no expansion verifies, the best unverified expansion is
kept and the pack is marked invalid (as greedy escalates). The final
walked sequence is the highest-scoring hypothesis.

The paired comparison greedy vs beam is computed WITHIN this run on the
same fold models, so fold-0 head-init nondeterminism (documented in run 9)
cannot contaminate the pairing.

## Metrics

- `exact_sequence_rate` per width (headline).
- `walk_stage_accuracy` per width (mean over packs).
- Per-pack paired exact: greedy-only, beam-only, both, neither, McNemar
  exact p (packs, n=73).
- `packs_valid`, `retries`, `escalations`, `guard_violations` per width.

## Gates (measurement run)

| gate | floor |
| --- | --- |
| `exact_sequence_rate` (beam5) | `> 0` (non-degenerate) |
| `walk_stage_accuracy` (beam5) | `>= 0.50` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `no_promotion` | required |

## Pre-declared reading (paired, beam5 vs greedy)

- **Beam significantly better (McNemar p <= 0.05)**: the early-mistake
  cascade is real and search recovers it; keep beam and widen or add a
  score term next.
- **No significant difference**: the block head's sequence score cannot
  tell the right prefix from the wrong one; search is not the lever and
  the next experiment is training robustness to the unit's own prefixes
  (self-prefix augmentation), not a wider beam.
- **Beam significantly worse**: the score actively prefers wrong
  continuations; revert to greedy and go to training robustness.

Beam3 is reported as a sensitivity check, never selected post hoc.

## Artifacts (`p1v21/`)

`walk.json` (per-pack greedy/beam3/beam5 walks + aggregate + paired
table), plus the standard fold/calibration artifacts from the 16a recipe.

## Unit

`devjev-code-block-assemble` `v0r21-beam-walk`. No capability claim
without all gates; no promotion without human review.
