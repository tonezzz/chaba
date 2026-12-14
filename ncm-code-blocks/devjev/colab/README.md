# Colab packaging -- DevJev P1 sweep

A free-runtime (Colab) way to re-run the P1 pipeline for the DevJev assemble
unit: self-test, dataset build, and an **exploratory** hyperparameter sweep.
No secrets, no spend, no promotion.

## Files

- `devjev_p1_sweep.ipynb` -- the notebook (self-test -> dataset -> sweep).
- `sweep.py` -- the sweep logic as reviewable code (hidden in {64,128,256} x
  dropout in {0.2,0.3,0.5}, block choice only, same hashed encoder and the
  same grouped 5-fold salt as every P1 run).

## How to run

1. Put the `ncm-code-blocks` folder in Google Drive (the repo is private).
2. Open the notebook in Colab, run all cells, adjust `REPO` if needed.
3. Artifacts land in `/content/devjev-sweep/sweep.json`.

A CPU runtime is enough; no GPU required. `p1_stages.py` writes `devjev/p1s5`
into the Drive copy, so nothing local is needed.

## Honesty rule

The sweep is **exploration, not a result**. Its numbers are not comparable to
the pre-registered runs and never override them. Any configuration that looks
good must be confirmed by a new pre-registered run against 16a (full gates:
param F1, ECE, shuffled control, replay, guard, non-degeneracy, paired
comparison) before it is claimed. Gates are never retuned after seeing sweep
numbers.
