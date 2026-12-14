# Needs-graph run 1 pre-registration

**Status:** PRE-REGISTERED before the first training run on the needs-graph
corpus. No result known when written. No retune after results. No secrets.
No spend. No adoption. No promotion.

Created 2026-12-14. New unit `devjev-needs-graph` -- the declared next
candidate after pipeline-next-step run 1 stopped (a NEW task, not a retune).
The pipeline-next-step result is untouched.

## Data

Same source selection as the pipeline corpus (permissively licensed GitHub
Actions workflow YAML + own workflows, 200-file cap, 5 per repo). Per
workflow file with at least one real `needs` edge: every ordered job pair
(A, B) yields one example. Positives: B is in A's `needs`. Negatives: up to
3 per positive, sampled deterministically from the file's non-edges (rng
seeded by the file's content sha256). Files with no edge are skipped.
Provenance per row (repo, license, path, blob sha, content sha, ref).
Repo-level 5-fold split, salt `devjev-needs-cv-20261214`.

## Task text

`Job A: runner ...; timeout ...; matrix ...; N steps; families... . Job B:
... . B listed before A: yes|no. Does A depend on B (A needs B)? Answer
needs or no-need.`

## Design (v0)

- Labels: `needs` / `no-need`; the same `p1_train.BlockHead` (2 outputs),
  same hyperparameters, loss and seed 42, hashed bag-of-tokens featurizer.
- No parameter heads in v0 (declared).

## Metrics

- **Primary:** AUC on the pooled out-of-fold P(needs).
- Secondary: accuracy at 0.5, majority baseline, per-fold AUC, shuffled-label
  control AUC (train labels permuted, seed 42 + fold).

## Gates

`AUC >= 0.70`; `control AUC <= 0.60`; non-degeneracy (both classes predicted
and present); provenance complete; `no_promotion`.

## Pre-declared reading (primary)

- **AUC >= 0.70 with control separated:** DAG structure is learnable from job
  profiles; keep the unit and scale the corpus.
- **AUC 0.60-0.70:** weak; only a clearly different target reopens it.
- **AUC < 0.60 or control not separated:** the pipeline task family stops
  here; report and stop.

## Artifacts (`needs-v1/`)

`split-declaration.json`, `results.json`, `predictions.json`.

## Unit

`devjev-needs-graph` `v0`. No capability claim without all gates; no
promotion without human review.
