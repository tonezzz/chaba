# DevJev P1 run 20 pre-registration (whole-pack assembly measurement)

**Status:** PRE-REGISTERED before the run. No run-20 result known when
written. No retune after results. No secrets. No authority keys. No
execution of rendered packs outside the local verifier. No spend. No
adoption. No promotion.

Created 2026-12-07 after run 19 closed the data line. Runs 1-19 are NOT
retuned or re-scored.

## Why run 20

Every P1 run so far scored single stage decisions against GOLD prefixes.
The product question is end-to-end: can the unit assemble a WHOLE pack when
each next step conditions on the unit's OWN previous choices? Run 20
measures that walk, including error compounding, stage validity, bounded
retry and escalation.

## Design

Unit: the 16a recipe (run 14 + temperature, plain argmax). Unchanged.

For each held-out pack (its natural `:stage` examples in the test fold):

1. Reconstruct the requirement text from the pack's stage-0 example
   (everything before `. So far:`).
2. Walk **exactly `len(gold stages)` steps** (budget = the pack's stage
   count; a designer would not know it, so this isolates choice quality
   from the stopping problem -- declared limitation).
3. At each step the task text is rebuilt from the CURRENT walked prefix
   (`So far: fetch a, emit b, prep c, run d` + `Already assembled: ...`).
4. The block head chooses the next block; parameter heads fill params using
   the CHOSEN block's one-hot (the honest test-time input; they were trained
   on gold-block one-hots).
5. Render + verify the chosen stage. On failure, try the next-best block
   (bounded retry, at most 2 alternatives); if none verifies, keep the
   top block and escalate.

## Metrics (reported per fold and aggregate)

- `exact_sequence_rate` -- headline: walked sequence == gold sequence.
- `walk_stage_accuracy` -- per-stage match during the walk (compounding).
- `independent_estimate` -- mean stage accuracy over gold-prefix examples
  raised to the mean stage count (what independence would predict).
- `packs_valid` -- all walked stages render + verify.
- `retries`, `escalations`.

## Gates (a measurement run; the capability floor is minimal)

| gate | floor |
| --- | --- |
| `exact_sequence_rate` | `> 0` (non-degenerate) |
| `walk_stage_accuracy` | `>= 0.50` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `no_promotion` | required |

## Pre-declared reading

- **exact_sequence_rate far below independent_estimate**: compounding is
  the dominant loss; the next lever is a search/repair loop (beam or
  backtracking), not better single-stage accuracy.
- **exact_sequence_rate close to independent_estimate**: the walk is as
  good as the single-stage unit implies; the lever is stage accuracy.
- Retries/escalations are reported, never tuned.

## Artifacts (`p1v20/`)

`results.json` (fold-stage metrics reused), `walk.json` (per-pack walks),
`gates.json`, plus the standard fold/calibration artifacts.

## Unit

`devjev-code-block-assemble` `v0r20-whole-pack`. No capability claim
without all gates; no promotion without human review.
