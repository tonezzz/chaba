# Pre-registered CPU retrain: k-means init + relative dead-code restart

Card: OPS-1325. Run: 2026-11-27. CPU only, no network, no paid spend.

## Pre-registration and amendment

`pre-registration.json` was written **before** the run. An amendment was also
written **before** any result was seen: the originally fixed measurement slice
`data-v2[200:400]` turned out to be training data (`data/sudoku_train.pt` is
identical to `data-v2[0:3000]`), so the gate was moved to the genuinely unseen
slice `data-v2[3000:3200]`. The original slice is reported only for
comparability. Gates: mean per-level codebook utilisation **>= 0.50** and
pad-excluded recon accuracy **>= 0.95** (Sudoku ids contain no pad tokens).

## Intervention

From `configs/ncm-v2.yaml`, unchanged except:
- `kmeans_init_level()` applied to all 12 levels from 512 sampled boards
  (per-level pre-quant residuals; 8 k-means iterations);
- relative dead-code restart: revive codes whose EMA cluster size drops below
  **25% of that level's maximum**, seeded from current latents;
- 250 updates, batch 64, seed 42, all other hyperparameters identical.

Training was executed in five 50-step chunks with model + optimizer + RNG
checkpointing because two prior monolithic runs were killed by server
restarts. Resume logs reproduce the original trajectory exactly (e.g. step
100 loss=0.9134 recon=0.0512 in both runs), so the budget and RNG stream are
preserved. Checkpoint: `runs/ncm-v2-fixed/tokenizer.pt`.

## Results

| slice | recon acc | mean utilisation | mean entropy (max 4 bits) |
| --- | --- | --- | --- |
| **gate** `data-v2[3000:3200]` (unseen) | **1.000** | **0.5000** | 1.8128 |
| comparison `data-v2[200:400]` | 1.000 | 0.5052 | 1.8197 |
| official tokenizer, same gate slice | 1.000 | 0.7969 | 3.2747 |

Per-level unique codes / 16 on the gate slice:

- fixed tokenizer: `2, 1, 3, 1, 2, 7, 13, 16, 14, 15, 12, 10`
- official tokenizer: `14, 3, 12, 14, 2, 15, 15, 15, 15, 16, 16, 16`
- original toy (older slice): `1,1,1,1,1,1,1,1,1,1,2,7`

## Gate decision

- primary utilisation >= 0.50: **PASS, but exactly on the boundary** (0.5000).
- secondary recon >= 0.95: **PASS** (1.000).
- both: **PASS** -> per the pre-registration, this **justifies further NCM
  work**. It does **not** validate the approach for code generation: the
  remaining utilisation gap to the official checkpoint (0.50 vs 0.797) and
  the near-dead coarse levels (1–3 codes at levels 0–4) mean the result is a
  partial recovery, not parity.

## Interpretation

The intervention broke the permanent collapse: utilisation rose ~5x over our
toy (0.099 -> 0.500) and held-out reconstruction went 0.805 -> 1.000. The
relative restart kept fine levels alive; the coarse levels still carry very
few codes, which may be legitimate (level 0 has only one slot) but is far
from the official checkpoint's coverage. The knife-edge primary gate means
any further NCM work should re-check utilisation with a larger held-out set
and a stricter margin before treating the hypothesis as confirmed.

The composition-lane result (+0.4167 median advantage on 36 packs x 3 reps,
strict contracts, zero guard violations) is unchanged and remains the
pragmatic positive outcome.

## Reproduce

```
cd /home/tony/tony-projects/ncm-code-blocks/ncm-trained
for n in 50 100 150 200 250; do
  ATEN_CPU_CAPABILITY=default OMP_NUM_THREADS=4 \
    .venv/bin/python -u train_tokenizer_fixed.py --stop-at $n
done
```
