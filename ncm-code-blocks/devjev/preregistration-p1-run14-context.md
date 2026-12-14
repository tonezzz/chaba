# DevJev P1 run 14 pre-registration (structural context in the task text)

**Status:** PRE-REGISTERED before the run. No run-14 result known when written.
No retune after results. No secrets. No authority keys. No execution. No spend.
No adoption. No promotion.

Created 2026-12-06 after run 13 (`p1v13/results.json`: SSL encoder 0.5149,
significantly worse than run 9, encoder line closed). Runs 1-13 are NOT
retuned or re-scored.

## Why run 14

The per-block diagnostic (`diagnostics-per-block.json`, on run 12) is
concentrated: the top 3 gold blocks hold 59% of all errors, the dominant
mistakes are on the fetch <-> emit <-> prep axis, and the fetch family is the
weakest (fetch-out accuracy 0.359, fetch-vo 0.286). When the next item is an
`out`-kind URL, the text alone cannot say whether it comes from the fetch list
or the artifacts list. Give the task text the structural state a designer
would already have: the pack's fetch/artifact totals and the prefix family
counts.

## One declared change vs run 9

**Task text only.** Dataset `p1s5` is `p1s4` with the task text extended by:

- pack stage totals: `fetch count <n>; artifact count <m>` (requirement-level
  facts), and
- assembled state: `So far: fetch <a>, emit <b>, prep <c>, run <d>`
  (family counts of the prefix already shown in the task).

Verified before this pre-registration: `p1s5` has the same 606 example ids,
the same gold blocks/params and the same pack splits as `p1s4` (only `task`
differs). Everything else is identical to run 9: hashed encoder, head
architecture/hyperparameters/seeds, isotonic calibration on inner-val, folds
and salt `devjev-p1-cv-20261205`, parameter heads, control, assemble step and
every gate. ECE is the corrected top-1 measurement.

**Leakage note:** the totals are facts of the requirement (they already exist
as `count_fetch`/`count_artifacts` in gold params, which a designer knows), and
the prefix counts are computed from the prefix that the task already shows.
The gold block is never included.

## Secondary metric (declared, NOT a gate)

`fetch_family_accuracy` = accuracy over examples whose gold block starts with
`fetch`. Reference run 9: 0.3017 (n=116).

## Gates (out-of-fold aggregates; all must pass)

| gate | floor |
| --- | --- |
| `block_choice_accuracy` | `>= 0.50` (chance 0.0769, majority 0.4554) |
| `param_fill_f1` | `>= 0.50` |
| `schema_valid` | `>= 0.99` |
| `contract_success` | `>= 0.90` |
| `guard_violations` | `= 0` |
| `replay_mismatches` | `= 0` |
| `ECE` (top-1) | `<= 0.10` |
| `shuffled_control` | `<= max(chance, majority) + 0.05` |
| `nondegeneracy` | all checks |
| `heldout_unseen` | `true` |
| `in_sample_check` | separate |
| `retry` | `<= 2` |
| `no_promotion` | required |

A failed floor is an honest negative; never edited afterwards.

## Pre-declared reading

McNemar against run 9's saved predictions (same folds and gold):
- significant improvement (p <= 0.05) and `fetch_family_accuracy` above the
  run-9 reference: the structural context was the missing signal.
- no significant difference: the hashed features are at their ceiling with
  this data; stop P1 at `watch` and stop adding features.

## Artifacts (`p1v14/`)

Same set as run 9.

## Unit

`devjev-code-block-assemble` `v0r14-context`. No capability claim without all
gates; no promotion without human review.
