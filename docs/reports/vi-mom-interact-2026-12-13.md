# VI score x momentum interaction (2026-12-13)

1377 TH obs, 1332 with 6m momentum.


## fwd_6 (n=1176)

Spearman: score 0.1268, mom6 -0.0009, combo 0.0866, mom12 -0.0028

2x2 (score-half x mom6-half, within date):

| cell | n | mean fwd | excess vs bench |
|---|---|---|---|
| S+M+ | 315 | +5.2% | -1.5% |
| S+M- | 272 | +7.9% | +0.7% |
| S-M+ | 272 | +3.8% | -3.4% |
| S-M- | 317 | +0.7% | -6.0% |

Mom6 quintiles within score-top-half:

| q | n | mean | excess |
|---|---|---|---|
| 1 | 117 | +10.2% | +0.7% |
| 2 | 117 | +3.2% | -3.0% |
| 3 | 117 | +5.0% | -1.2% |
| 4 | 117 | +5.5% | -1.2% |
| 5 | 117 | +8.0% | +1.9% |

Combo (score+mom rank) quintiles:

| q | n | mean | excess |
|---|---|---|---|
| 1 | 235 | +6.4% | +0.2% |
| 2 | 235 | +5.6% | -1.0% |
| 3 | 235 | +2.5% | -4.2% |
| 4 | 235 | +4.6% | -2.8% |
| 5 | 235 | +2.7% | -5.2% |

## fwd_12 (n=1020)

Spearman: score 0.1895, mom6 -0.0076, combo 0.1274, mom12 0.0383

2x2 (score-half x mom6-half, within date):

| cell | n | mean fwd | excess vs bench |
|---|---|---|---|
| S+M+ | 275 | +8.7% | -4.0% |
| S+M- | 234 | +6.9% | -5.0% |
| S-M+ | 234 | -0.2% | -12.0% |
| S-M- | 277 | -0.9% | -13.6% |

Mom6 quintiles within score-top-half:

| q | n | mean | excess |
|---|---|---|---|
| 1 | 101 | +16.5% | -0.0% |
| 2 | 101 | +3.4% | -8.1% |
| 3 | 101 | +5.5% | -6.1% |
| 4 | 101 | +8.2% | -3.3% |
| 5 | 101 | +4.8% | -5.4% |

Combo (score+mom rank) quintiles:

| q | n | mean | excess |
|---|---|---|---|
| 1 | 204 | +9.4% | -1.8% |
| 2 | 204 | +3.8% | -7.9% |
| 3 | 204 | -0.4% | -10.7% |
| 4 | 204 | +4.1% | -9.4% |
| 5 | 204 | +1.4% | -13.5% |

## Caveats
- Single window, overlapping obs; exploratory.
- mom uses adjclose (total return); no momentum-crash/reversal overlays.
- Multiple variants tested — discount single-cell 'wins'.

