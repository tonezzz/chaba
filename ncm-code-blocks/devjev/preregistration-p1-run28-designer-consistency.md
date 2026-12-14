# Design-consistency run 1 pre-registration

**Status:** PRE-REGISTERED before the first run. No result known when
written. No retune after results. No secrets. No spend. No adoption. No
promotion.

Created 2026-12-14. New unit `devjev-requirement-validate` -- the designer
half of the concept: a designer writes requirements; this unit checks them
against the pack's facts. NEW task, not comparable to 16a and not a retune
of the pipeline runs.

## Task

Two candidate requirement lines for one pack, exactly one of them the real
line. Choose A or B. Balanced by construction (chance 0.5).

Task text:

```
Pack facts: Pack sequence (N stages): <block > block > ...>. Pack params: <k=v, ...>.
Candidate A: Pack requirement: needs ...; timeout class ...; fetch count ...; artifact count ...
Candidate B: ...
Which candidate is the correct requirement for this pack? Answer A or B.
```

## Data

From `p1s5` (the 73 real packs, gold stage sequences and gold params).
Per pack: the real requirement head (identical across its stage rows) and 4
mutations, each changing exactly one fact:

1. `fetch count` + 1
2. `artifact count` + 1
3. `timeout class` changed to a different declared class
4. one need key dropped (first key; if none, `disk_gb` added)

Candidate order is randomized per example with a pack-seeded rng
(`default_rng(int(sha256(pack)[:8], 16))`); gold is the label of the real
line. 73 packs x 4 = ~292 examples. 5 folds by pack, salt
`devjev-designer-cv-20261214`.

## Design (v0)

Hashed bag-of-tokens featurizer, `p1_train.BlockHead` (2 outputs), same
hyperparameters, loss, seed 42. No parameter heads (declared).

## Metrics

- **Primary:** out-of-fold accuracy.
- Baselines: 0.5 by construction; shuffled-label control (seed 42 + fold).

## Gates

`accuracy >= 0.60`; `control <= 0.55`; non-degeneracy (both labels
predicted); `no_promotion`.

## Pre-declared reading (primary)

- **Accuracy >= 0.60 with control separated:** the unit can catch designer
  inconsistencies; scale with harder mutations (multi-fact, semantic).
- **0.52-0.60:** weak; only a different formulation reopens it.
- **At or below 0.52, or control not separated:** stop; the designer check
  is not learnable from this text form.

## Artifacts (`p1v28/`)

`results.json`, `predictions.json`, `examples.json` (the generated pairs).

## Unit

`devjev-requirement-validate` `v0`. No capability claim without all gates;
no promotion without human review.
