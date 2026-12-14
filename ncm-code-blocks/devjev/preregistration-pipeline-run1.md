# Pipeline-next-step run 1 pre-registration

**Status:** PRE-REGISTERED before the first training run on the pipeline
corpus. No result known when written. No retune after results. No secrets.
No spend. No adoption. No promotion.

Created 2026-12-14. New unit `devjev-pipeline-next-step` (spec:
`pipeline-task-spec.md`). This is a NEW task, not a variant of
`devjev-code-block-assemble`; the 16a comparison does not apply.

## Data

Silver examples derived from GitHub Actions workflow YAML of
permissively licensed repos (MIT/Apache-2.0/BSD-2/BSD-3/ISC, checked per
repo) plus this workspace's own workflows (license `own`). Derived examples
and provenance only; raw third-party YAML is never written. Deduplicated by
content sha256. 5 folds by salted hash of repo (`devjev-pipeline-cv-20261214`),
never by file.

## Design (v0)

- One example per step position `k >= 1` of a job; task text per the spec
  (`Job requirement: runner ...; needs ...; timeout ...; matrix ...;
  steps ...; artifacts ...; fetches ... . So far: ... . Assembled before:
  ... . Remaining steps: ... . Choose the next step block.`).
- Block vocabulary rebuilt per fold from TRAIN repos only: top K=16 by
  train frequency plus `other`; task text is rebuilt from the mapped
  vocabulary so no fold sees test-derived block names.
- Featurizer: the same frozen hashed bag-of-tokens as the baseline unit
  (`p1_train.featurize`). Head: `p1_train.BlockHead`, same hyperparameters,
  loss, seed 42.
- No parameter heads in v0 (block choice only, declared).

## Metrics

- **Primary:** out-of-fold next-step accuracy over all examples.
- Baselines: majority of TRAIN gold per fold; shuffled-label control
  (labels permuted within train, seed 42 + fold); chance.

## Gates

`accuracy >= 0.50`; `shuffled_control <= max(chance, majority) + 0.05`;
non-degeneracy (>= 2 predicted and >= 2 gold blocks); provenance complete on
every row; `no_promotion`.

## Pre-declared reading (primary)

- **Accuracy >= 0.50 and clearly above majority:** the pipeline task is
  learnable; scale the corpus and add parameter heads
  (timeout/runner/artifact counts).
- **At or below majority, or control not separated:** the next-step target
  on step sequences is not the right pipeline task; next candidate is
  job-level `needs`-graph prediction (which job runs next given the DAG),
  decided by a new pre-registration -- not by retuning this one.

## Artifacts (`pipeline-v1/`)

`split-declaration.json`, `results.json`, `predictions.json`, `vocab.json`.

## Unit

`devjev-pipeline-next-step` `v0`. No capability claim without all gates;
no promotion without human review.
