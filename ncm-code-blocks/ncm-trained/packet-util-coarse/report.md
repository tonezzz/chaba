# Pre-registered intervention: aggressive coarse-level dead-code restart

Card: OPS-1325. Pre-registered 2026-11-29; run completed 2026-11-30.
CPU only, no network, no paid spend.

## Pre-registration

`pre-registration.json` was written before the run and left immutable. It
hypothesised that raising the relative dead-code restart fraction from 0.25 to
0.50 on levels 0-4 would lift coarse utilisation to >= 0.25 and overall
utilisation to >= 0.55 without hurting reconstruction. Three gates were
registered: primary >= 0.55 overall, secondary >= 0.25 coarse 0-4, tertiary
>= 0.95 recon. All three had to pass to earn a serious further look; if recon
fell below 0.95, the decision was to revert to the `packet-util-fix` recipe as
best known.

**Note on a pre-registration figure:** its rationale quotes the official coarse
mean as 0.5625. That was an arithmetic slip in the earlier confirmation
narrative. The confirmation packet's own per-level data, and an independent
re-measurement here (`measure_official_coarse_slice.py` ->
`official_reference.json`), give **0.5875** on the identical slice. No gate or
threshold was changed.

## Intervention

From `configs/ncm-v2.yaml`, identical to `packet-util-fix` except:

- relative dead-code restart fraction **0.50 for levels 0-4**, 0.25 for levels
  5-11 (previously 0.25 everywhere);
- everything else unchanged: seed 42, batch 64, 250 updates, k-means init
  (8 iterations) on all 12 levels, same training data.

Run in five 50-step chunks with model + optimizer + RNG checkpointing.
Checkpoint: `runs/ncm-v2-coarse/tokenizer.pt`.

## Results

All on the same 2000-board slice `data-v2[4000:6000]`, disjoint from training
`[0:3000]` and the earlier gate slice `[3000:3200]`.

| tokenizer | recon acc | mean utilisation | coarse 0-4 | mean entropy (max 4 bits) |
| --- | --- | --- | --- | --- |
| coarse restart (this run) | **0.57016** | 0.6250 | 0.2500 | 1.9814 |
| previous best `ncm-v2-fixed` | 1.000 | 0.5260 | 0.1125 | 1.8066 |
| official `sudoku/easy` | 1.000 | 0.8073 | 0.5875 | 3.2754 |

Per-level unique codes / 16:

- coarse restart: `5, 1, 4, 3, 7, 13, 9, 16, 16, 16, 15, 15`
- previous best: `2, 1, 3, 1, 2, 8, 14, 16, 14, 16, 14, 10`
- official: `16, 3, 12, 14, 2, 15, 15, 15, 15, 16, 16, 16`

The training log shows the failure mode: recon fell to ~0.0127 by step 150,
then rose sharply to ~2.0 by step 199 and stayed around 1.9-2.1 through step
249. A 0.50 relative threshold marks every code below half the level maximum
as dead on essentially every forward pass; it keeps many codes nominally alive
but repeatedly overwrites them with fresh latents, so the coarse-to-fine
residual stack never settles. The 0.25 fraction in `packet-util-fix` is the
stronger setting that still reconstructs.

## Gate decision

- primary utilisation >= 0.55: **PASS** (0.6250).
- secondary coarse 0-4 >= 0.25: **PASS, exactly on the boundary** (0.2500).
- tertiary recon >= 0.95: **FAIL** (0.57016).
- Pre-registered decision: **revert to the `packet-util-fix` recipe as the
  best known tokenizer.** NCM proper stays parked in `lab`, no adoption and
  no spend. OPS-1325 remains `review_by: 2026-12-25`.

## Interpretation

The intervention did what it claimed on codebook coverage: overall utilisation
0.526 -> 0.625 and coarse 0.1125 -> 0.2500, mostly by reviving levels 2-4. But
reconstruction collapsed from 1.000 to 0.570, so those codes are not carrying
a usable reconstruction of the board. This is a useful negative result:
coarse utilisation is a gateable but insufficient proxy. Any future NCM work
must keep recon as a hard co-gate and should not push the restart fraction to
0.50. The cheapest next step, if revisited, is a milder coarse-only fraction
(e.g. 0.35) with the same three gates — still pre-registered before running.

The composition-lane result (+0.4167 median advantage on 36 packs x 3 reps,
strict contracts, zero guard violations) is unchanged and remains the
pragmatic positive outcome.

## Reproduce

```
cd /home/tony/tony-projects/ncm-code-blocks/ncm-trained
: > /tmp/opencode/coarse-run.log
for n in 50 100 150 200 250; do
  ATEN_CPU_CAPABILITY=default OMP_NUM_THREADS=4 \
    .venv/bin/python -u train_tokenizer_coarse.py --stop-at $n \
    >> /tmp/opencode/coarse-run.log 2>&1
done
ATEN_CPU_CAPABILITY=default OMP_NUM_THREADS=4 \
  .venv/bin/python -u measure_official_coarse_slice.py
```
