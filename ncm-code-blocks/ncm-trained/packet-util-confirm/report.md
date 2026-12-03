# Confirmation measurement: 2000 fresh unseen boards

Card: OPS-1325. Run: 2026-11-29. CPU only, no network, no paid spend.
Pre-registered in `pre-registration.json` before the measurement.

## Question

The corrected tokenizer passed the previous gate with mean utilisation exactly
0.5000 on 200 boards. Was that a small-sample artifact? Measurement on a fresh
2000-board slice `data-v2[4000:6000]`, disjoint from the toy training set
`[0:3000]` and the earlier gate slice `[3000:3200]`.

## Results

| tokenizer | recon acc | mean utilisation | mean entropy (max 4 bits) |
| --- | --- | --- | --- |
| corrected `ncm-v2-fixed` | 1.000 | 0.5260 | 1.8066 |
| official `sudoku/easy` | 1.000 | 0.8073 | 3.2754 |

Per-level unique codes / 16:

- corrected: `2, 1, 3, 1, 2, 8, 14, 16, 14, 16, 14, 10`
- official: `16, 3, 12, 14, 2, 15, 15, 15, 15, 16, 16, 16`

Mean utilisation of coarse levels 0–4: corrected **0.1125**, official
**0.5875**. Fine levels 6–11 are much closer to parity. (Correction 2026-11-30:
the earlier narrative quoted 0.5625; the per-level data above and an
independent re-measurement in `packet-util-coarse/official_reference.json`
give 0.5875.)

## Gate decision

- primary utilisation >= 0.55: **FAIL** (0.5260).
- secondary recon >= 0.95: **PASS** (1.000).
- Pre-registered decision: **NCM proper stays parked** — knife-edge, no
  adoption. Not a small-sample artifact (the 0.50 result reproduced at 0.526
  on 10x more boards), but the required margin above the floor was not met.

## Interpretation

The training-recipe fix is real and reproducible: 0.099 -> ~0.526 utilisation
and 0.805 -> 1.000 held-out reconstruction across two independent unseen
slices. The remaining deficit is concentrated in the coarse levels, especially
level 0 (2 codes vs the official 16), while fine levels 6–11 are near parity.
That is the natural next target if the hypothesis is pursued further, but it
would need a new pre-registered intervention; this packet does not start one.

The composition-lane result (+0.4167 median advantage, strict contracts, zero
guard violations) is unchanged and remains the pragmatic positive outcome.
OPS-1325 stays in `lab` with `review_by: 2026-12-25`.

## Reproduce

```
cd /home/tony/tony-projects/ncm-code-blocks/ncm-trained
ATEN_CPU_CAPABILITY=default OMP_NUM_THREADS=4 .venv/bin/python -u confirm_utilisation.py
```
