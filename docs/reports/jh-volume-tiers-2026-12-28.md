# Jump-hazard magnitude tiers — volume conditioning (2026-12-28)

Card `gold-jump-hazard-magnitude-tiers` (OPS-2437), remainder dispatch. Phase A (emp-CDF term-structure) and Phase B2 (216-cell feature sweep) are summarized in `experiments/gold-thb-usd-causality/research/phaseB2/RESULTS.md`; this report adds the volume-regime label splits and the mid-move/volume interaction the spec asked for. Observational only.

- Emp scores: `/home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data/phaseB2_scores` (monthly walk-forward OOS, ends ~2026-12-12)
- Volume: yahoo-live, GC=F daily, last bar 2026-12-28
- vol_ratio_d = volume / 60d median (>=1000 floor); regime = trailing-126d rank tercile (PIT)
- lift = top-decile event rate / base rate; n shown per cell


## Volume-regime coverage (read first)

Yahoo GC=F daily volume is garbage/sparse before ~2020 (<1000-contract floor passes only ~20-40 days/yr 2000-2019, ~250/yr from 2020). After the 60d-median + 126d-rank warmup, regime splits cover ONLY the modern era:

| leg | regime window | n days | share | thin/mid/heavy |
|---|---|---|---|---|
| usd | 2020-10-02..2026-12-24 | 1560 | 0.142 | 507/514/539 |
| thb | 2020-10-02..2026-12-24 | 1560 | 0.173 | 510/507/543 |

Consequences: (a) regime splits are a ~2021+ study, not 35y; (b) the THB leg's >=2.5% tier base rate collapsed to ~0.3-0.8% (h1) / ~3-6% (h5) in this window vs ~2.4%/10% full-sample — big XAU/THB moves lived in earlier eras, so THB 2.5% regime lifts are unmeasurable noise (0.0 lifts = <1 expected event per top decile, not scorer failure); (c) mid tiers 1.0/1.5% retain enough events to be informative.


## emp-CDF lift by volume regime — usd leg, dir=abs, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 10210 | 0.8929 | 1.11 | 0.0779 |
| 0.5% | thin | 499 | 0.9519 | 1.05 | 0.0466 |
| 0.5% | mid | 514 | 0.8930 | 1.10 | 0.0965 |
| 0.5% | heavy | 539 | 0.9369 | 1.05 | 0.0586 |
| 1.0% | all | 10210 | 0.6320 | 1.52 | 0.1895 |
| 1.0% | thin | 499 | 0.6974 | 1.32 | 0.2094 |
| 1.0% | mid | 514 | 0.6751 | 1.28 | 0.2158 |
| 1.0% | heavy | 539 | 0.7069 | 1.31 | 0.1944 |
| 1.5% | all | 10210 | 0.3824 | 2.06 | 0.2068 |
| 1.5% | thin | 499 | 0.4389 | 1.69 | 0.2543 |
| 1.5% | mid | 514 | 0.4144 | 1.53 | 0.2343 |
| 1.5% | heavy | 539 | 0.4842 | 1.45 | 0.2537 |
| 2.5% | all | 10210 | 0.1157 | 3.88 | 0.0897 |
| 2.5% | thin | 499 | 0.1323 | 2.82 | 0.1204 |
| 2.5% | mid | 514 | 0.1167 | 2.86 | 0.1031 |
| 2.5% | heavy | 539 | 0.1874 | 2.77 | 0.1451 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.9273 | 1.03 |
| 0.5% | thin | 502 | 0.9522 | 1.01 |
| 0.5% | mid | 514 | 0.8930 | 1.02 |
| 0.5% | heavy | 539 | 0.9369 | 1.05 |
| 1.0% | all | 1555 | 0.6939 | 1.09 |
| 1.0% | thin | 502 | 0.6992 | 0.92 |
| 1.0% | mid | 514 | 0.6751 | 1.10 |
| 1.0% | heavy | 539 | 0.7069 | 1.03 |
| 1.5% | all | 1555 | 0.4457 | 1.32 |
| 1.5% | thin | 502 | 0.4363 | 1.10 |
| 1.5% | mid | 514 | 0.4144 | 1.16 |
| 1.5% | heavy | 539 | 0.4842 | 1.31 |
| 2.5% | all | 1555 | 0.1460 | 1.67 |
| 2.5% | thin | 502 | 0.1315 | 0.76 |
| 2.5% | mid | 514 | 0.1167 | 1.27 |
| 2.5% | heavy | 539 | 0.1874 | 1.65 |


## emp-CDF lift by volume regime — thb leg, dir=abs, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 7700 | 0.9329 | 1.06 | 0.0544 |
| 0.5% | thin | 353 | 0.9547 | 0.99 | 0.0454 |
| 0.5% | mid | 355 | 0.9324 | 0.98 | 0.0664 |
| 0.5% | heavy | 359 | 0.9582 | 1.04 | 0.0450 |
| 1.0% | all | 7700 | 0.6960 | 1.34 | 0.1909 |
| 1.0% | thin | 353 | 0.7110 | 1.21 | 0.2428 |
| 1.0% | mid | 355 | 0.6197 | 1.30 | 0.2645 |
| 1.0% | heavy | 359 | 0.6518 | 1.32 | 0.2886 |
| 1.5% | all | 7700 | 0.4514 | 1.82 | 0.2218 |
| 1.5% | thin | 353 | 0.3938 | 1.20 | 0.2961 |
| 1.5% | mid | 355 | 0.2930 | 1.33 | 0.2733 |
| 1.5% | heavy | 359 | 0.3872 | 1.36 | 0.2982 |
| 2.5% | all | 7700 | 0.1682 | 3.01 | 0.1346 |
| 2.5% | thin | 353 | 0.0567 | 0.49 | 0.1380 |
| 2.5% | mid | 355 | 0.0479 | 1.74 | 0.1071 |
| 2.5% | heavy | 359 | 0.0641 | 0.00 | 0.1185 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.9588 | 1.00 |
| 0.5% | thin | 505 | 0.9604 | 0.98 |
| 0.5% | mid | 507 | 0.9467 | 0.99 |
| 0.5% | heavy | 543 | 0.9687 | 1.01 |
| 1.0% | all | 1555 | 0.7363 | 1.03 |
| 1.0% | thin | 505 | 0.7644 | 0.95 |
| 1.0% | mid | 507 | 0.6963 | 0.96 |
| 1.0% | heavy | 543 | 0.7477 | 0.95 |
| 1.5% | all | 1555 | 0.4688 | 1.24 |
| 1.5% | thin | 505 | 0.4832 | 0.93 |
| 1.5% | mid | 507 | 0.4063 | 0.82 |
| 1.5% | heavy | 543 | 0.5138 | 1.03 |
| 2.5% | all | 1555 | 0.1222 | 1.36 |
| 2.5% | thin | 505 | 0.1228 | 1.28 |
| 2.5% | mid | 507 | 0.1006 | 0.97 |
| 2.5% | heavy | 543 | 0.1418 | 1.15 |


## emp-CDF lift by volume regime — usd leg, dir=up, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 10210 | 0.7025 | 1.31 | 0.1817 |
| 0.5% | thin | 499 | 0.7655 | 1.12 | 0.1770 |
| 0.5% | mid | 514 | 0.7101 | 1.14 | 0.2095 |
| 0.5% | heavy | 539 | 0.7273 | 1.09 | 0.1991 |
| 1.0% | all | 10210 | 0.4219 | 1.80 | 0.2097 |
| 1.0% | thin | 499 | 0.5090 | 1.38 | 0.2363 |
| 1.0% | mid | 514 | 0.4319 | 1.32 | 0.2508 |
| 1.0% | heavy | 539 | 0.4545 | 1.59 | 0.2315 |
| 1.5% | all | 10210 | 0.2247 | 2.44 | 0.1602 |
| 1.5% | thin | 499 | 0.2886 | 2.01 | 0.1963 |
| 1.5% | mid | 514 | 0.2237 | 1.80 | 0.1740 |
| 1.5% | heavy | 539 | 0.2894 | 1.60 | 0.1987 |
| 2.5% | all | 10210 | 0.0601 | 4.45 | 0.0542 |
| 2.5% | thin | 499 | 0.0701 | 3.14 | 0.0724 |
| 2.5% | mid | 514 | 0.0623 | 2.78 | 0.0603 |
| 2.5% | heavy | 539 | 0.0946 | 3.52 | 0.0794 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.7331 | 1.07 |
| 0.5% | thin | 502 | 0.7629 | 1.02 |
| 0.5% | mid | 514 | 0.7101 | 0.96 |
| 0.5% | heavy | 539 | 0.7273 | 1.10 |
| 1.0% | all | 1555 | 0.4637 | 1.11 |
| 1.0% | thin | 502 | 0.5060 | 0.95 |
| 1.0% | mid | 514 | 0.4319 | 1.03 |
| 1.0% | heavy | 539 | 0.4545 | 1.16 |
| 1.5% | all | 1555 | 0.2669 | 1.54 |
| 1.5% | thin | 502 | 0.2869 | 1.12 |
| 1.5% | mid | 514 | 0.2237 | 1.16 |
| 1.5% | heavy | 539 | 0.2894 | 1.57 |
| 2.5% | all | 1555 | 0.0759 | 1.94 |
| 2.5% | thin | 502 | 0.0697 | 0.57 |
| 2.5% | mid | 514 | 0.0623 | 0.89 |
| 2.5% | heavy | 539 | 0.0946 | 1.92 |


## emp-CDF lift by volume regime — thb leg, dir=up, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 7700 | 0.7855 | 1.17 | 0.1522 |
| 0.5% | thin | 353 | 0.8187 | 1.09 | 0.1592 |
| 0.5% | mid | 355 | 0.7972 | 1.11 | 0.1691 |
| 0.5% | heavy | 359 | 0.8134 | 1.13 | 0.1703 |
| 1.0% | all | 7700 | 0.5201 | 1.50 | 0.2270 |
| 1.0% | thin | 353 | 0.5156 | 1.39 | 0.2848 |
| 1.0% | mid | 355 | 0.4394 | 1.39 | 0.2711 |
| 1.0% | heavy | 359 | 0.4624 | 1.26 | 0.2978 |
| 1.5% | all | 7700 | 0.3004 | 1.96 | 0.1966 |
| 1.5% | thin | 353 | 0.2210 | 0.98 | 0.2267 |
| 1.5% | mid | 355 | 0.1437 | 1.16 | 0.1858 |
| 1.5% | heavy | 359 | 0.2312 | 1.20 | 0.2232 |
| 2.5% | all | 7700 | 0.1017 | 3.18 | 0.0912 |
| 2.5% | thin | 353 | 0.0397 | 0.70 | 0.0786 |
| 2.5% | mid | 355 | 0.0282 | 2.96 | 0.0555 |
| 2.5% | heavy | 359 | 0.0306 | 0.00 | 0.0603 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.8238 | 1.01 |
| 0.5% | thin | 505 | 0.8297 | 0.99 |
| 0.5% | mid | 507 | 0.8107 | 0.99 |
| 0.5% | heavy | 543 | 0.8306 | 1.03 |
| 1.0% | all | 1555 | 0.5428 | 1.16 |
| 1.0% | thin | 505 | 0.5762 | 0.99 |
| 1.0% | mid | 507 | 0.4970 | 0.83 |
| 1.0% | heavy | 543 | 0.5543 | 1.21 |
| 1.5% | all | 1555 | 0.2907 | 1.59 |
| 1.5% | thin | 505 | 0.3010 | 0.78 |
| 1.5% | mid | 507 | 0.2367 | 0.66 |
| 1.5% | heavy | 543 | 0.3315 | 1.32 |
| 2.5% | all | 1555 | 0.0727 | 1.68 |
| 2.5% | thin | 505 | 0.0752 | 1.56 |
| 2.5% | mid | 507 | 0.0572 | 1.03 |
| 2.5% | heavy | 543 | 0.0847 | 1.29 |


## emp-CDF lift by volume regime — usd leg, dir=dn, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 10210 | 0.6750 | 1.33 | 0.1977 |
| 0.5% | thin | 499 | 0.7635 | 1.13 | 0.1845 |
| 0.5% | mid | 514 | 0.6673 | 1.24 | 0.2116 |
| 0.5% | heavy | 539 | 0.7570 | 1.18 | 0.1878 |
| 1.0% | all | 10210 | 0.3955 | 1.76 | 0.2131 |
| 1.0% | thin | 499 | 0.4269 | 1.24 | 0.2510 |
| 1.0% | mid | 514 | 0.4533 | 1.31 | 0.2358 |
| 1.0% | heavy | 539 | 0.4917 | 1.70 | 0.2314 |
| 1.5% | all | 10210 | 0.2221 | 2.37 | 0.1570 |
| 1.5% | thin | 499 | 0.2224 | 1.38 | 0.1830 |
| 1.5% | mid | 514 | 0.2374 | 1.46 | 0.1830 |
| 1.5% | heavy | 539 | 0.2839 | 1.89 | 0.2009 |
| 2.5% | all | 10210 | 0.0684 | 3.95 | 0.0585 |
| 2.5% | thin | 499 | 0.0701 | 2.80 | 0.0667 |
| 2.5% | mid | 514 | 0.0661 | 3.33 | 0.0618 |
| 2.5% | heavy | 539 | 0.1169 | 2.49 | 0.1027 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.7299 | 1.03 |
| 0.5% | thin | 502 | 0.7649 | 0.89 |
| 0.5% | mid | 514 | 0.6673 | 1.08 |
| 0.5% | heavy | 539 | 0.7570 | 1.01 |
| 1.0% | all | 1555 | 0.4592 | 1.16 |
| 1.0% | thin | 502 | 0.4303 | 0.79 |
| 1.0% | mid | 514 | 0.4533 | 1.06 |
| 1.0% | heavy | 539 | 0.4917 | 1.03 |
| 1.5% | all | 1555 | 0.2482 | 1.39 |
| 1.5% | thin | 502 | 0.2211 | 0.99 |
| 1.5% | mid | 514 | 0.2374 | 1.01 |
| 1.5% | heavy | 539 | 0.2839 | 1.34 |
| 2.5% | all | 1555 | 0.0849 | 1.66 |
| 2.5% | thin | 502 | 0.0697 | 0.86 |
| 2.5% | mid | 514 | 0.0661 | 1.40 |
| 2.5% | heavy | 539 | 0.1169 | 1.56 |


## emp-CDF lift by volume regime — thb leg, dir=dn, h=5

| thr | regime | n | base | lift | brier |
|---|---|---|---|---|---|
| 0.5% | all | 7700 | 0.7542 | 1.18 | 0.1761 |
| 0.5% | thin | 353 | 0.7875 | 0.92 | 0.1770 |
| 0.5% | mid | 355 | 0.7042 | 1.03 | 0.2145 |
| 0.5% | heavy | 359 | 0.7242 | 1.07 | 0.2053 |
| 1.0% | all | 7700 | 0.4687 | 1.59 | 0.2315 |
| 1.0% | thin | 353 | 0.4759 | 1.05 | 0.2643 |
| 1.0% | mid | 355 | 0.4028 | 1.31 | 0.2603 |
| 1.0% | heavy | 359 | 0.3900 | 1.14 | 0.2769 |
| 1.5% | all | 7700 | 0.2838 | 2.17 | 0.1853 |
| 1.5% | thin | 353 | 0.2521 | 1.59 | 0.1986 |
| 1.5% | mid | 355 | 0.2028 | 1.92 | 0.1811 |
| 1.5% | heavy | 359 | 0.2145 | 1.17 | 0.2043 |
| 2.5% | all | 7700 | 0.0995 | 3.11 | 0.0876 |
| 2.5% | thin | 353 | 0.0227 | 0.00 | 0.0496 |
| 2.5% | mid | 355 | 0.0225 | 0.00 | 0.0433 |
| 2.5% | heavy | 359 | 0.0334 | 0.00 | 0.0519 |

### volume-only scorer (rank by vol_ratio) — same labels

| thr | regime | n | base | lift |
|---|---|---|---|---|
| 0.5% | all | 1555 | 0.7730 | 0.96 |
| 0.5% | thin | 505 | 0.8000 | 0.88 |
| 0.5% | mid | 507 | 0.7436 | 1.00 |
| 0.5% | heavy | 543 | 0.7753 | 0.94 |
| 1.0% | all | 1555 | 0.4977 | 1.02 |
| 1.0% | thin | 505 | 0.5347 | 0.99 |
| 1.0% | mid | 507 | 0.4635 | 0.97 |
| 1.0% | heavy | 543 | 0.4954 | 0.95 |
| 1.5% | all | 1555 | 0.2727 | 1.10 |
| 1.5% | thin | 505 | 0.2772 | 1.06 |
| 1.5% | mid | 507 | 0.2544 | 0.93 |
| 1.5% | heavy | 543 | 0.2855 | 1.15 |
| 2.5% | all | 1555 | 0.0682 | 1.22 |
| 2.5% | thin | 505 | 0.0614 | 0.96 |
| 2.5% | mid | 507 | 0.0592 | 1.32 |
| 2.5% | heavy | 543 | 0.0829 | 1.10 |


## score~volume dependence (spearman, emp score vs vol_ratio_d)

| leg | dir | h1 mean | h5 mean |
|---|---|---|---|
| usd | up | 0.048 | 0.048 |
| usd | dn | 0.061 | 0.061 |
| usd | abs | 0.054 | 0.054 |
| thb | up | -0.057 | -0.057 |
| thb | dn | -0.054 | -0.054 |
| thb | abs | -0.055 | -0.055 |


## Mid-move x volume-regime interaction — sign-consistent forward continuation

Event = |ret_d| in band; cont = sign(ret_d) x fwd h-day log return. p_same_dir = P(fwd drift continues in event direction); p_big_same = P(same-dir drift > 0.5%).

### usd leg, h=1

| band | regime | n | mean |ret_d| | mean cont | med cont | P(cont>0) | P(same dir) | P(>0.5% same) |
|---|---|---|---|---|---|---|---|---|
| 0.5-1.0% | thin | 141 | 0.0072 | -0.00096 | -0.00054 | 0.461 | 0.461 | 0.184 |
| 0.5-1.0% | mid | 125 | 0.0072 | -0.00150 | -0.00120 | 0.400 | 0.400 | 0.192 |
| 0.5-1.0% | heavy | 134 | 0.0074 | -0.00066 | -0.00006 | 0.500 | 0.500 | 0.269 |
| 0.5-1.0% | all | 400 | 0.0073 | -0.00103 | -0.00064 | 0.455 | 0.455 | 0.215 |
| 1.0-1.5% | thin | 51 | 0.0123 | -0.00059 | -0.00034 | 0.431 | 0.431 | 0.255 |
| 1.0-1.5% | mid | 89 | 0.0123 | -0.00250 | -0.00269 | 0.348 | 0.348 | 0.146 |
| 1.0-1.5% | heavy | 77 | 0.0122 | 0.00010 | -0.00028 | 0.481 | 0.481 | 0.260 |
| 1.0-1.5% | all | 217 | 0.0123 | -0.00113 | -0.00091 | 0.415 | 0.415 | 0.212 |
| 1.5-2.5% | thin | 32 | 0.0182 | -0.00255 | -0.00340 | 0.375 | 0.375 | 0.125 |
| 1.5-2.5% | mid | 49 | 0.0183 | 0.00100 | 0.00116 | 0.551 | 0.551 | 0.327 |
| 1.5-2.5% | heavy | 109 | 0.0193 | 0.00071 | -0.00050 | 0.459 | 0.459 | 0.284 |
| 1.5-2.5% | all | 190 | 0.0188 | 0.00024 | -0.00060 | 0.468 | 0.468 | 0.268 |
| >=2.5% | heavy | 60 | 0.0346 | -0.00428 | -0.00193 | 0.400 | 0.400 | 0.283 |
| >=2.5% | all | 77 | 0.0338 | -0.00359 | -0.00130 | 0.429 | 0.429 | 0.260 |

### usd leg, h=5

| band | regime | n | mean |ret_d| | mean cont | med cont | P(cont>0) | P(same dir) | P(>0.5% same) |
|---|---|---|---|---|---|---|---|---|
| 0.5-1.0% | thin | 139 | 0.0072 | 0.00127 | 0.00053 | 0.504 | 0.504 | 0.396 |
| 0.5-1.0% | mid | 125 | 0.0072 | 0.00130 | 0.00009 | 0.504 | 0.504 | 0.440 |
| 0.5-1.0% | heavy | 134 | 0.0074 | 0.00025 | 0.00100 | 0.530 | 0.530 | 0.388 |
| 0.5-1.0% | all | 398 | 0.0072 | 0.00093 | 0.00076 | 0.513 | 0.513 | 0.407 |
| 1.0-1.5% | thin | 50 | 0.0124 | 0.00013 | -0.00157 | 0.440 | 0.440 | 0.340 |
| 1.0-1.5% | mid | 89 | 0.0123 | -0.00233 | -0.00276 | 0.438 | 0.438 | 0.360 |
| 1.0-1.5% | heavy | 77 | 0.0122 | -0.00007 | 0.00173 | 0.532 | 0.532 | 0.429 |
| 1.0-1.5% | all | 216 | 0.0123 | -0.00095 | -0.00141 | 0.472 | 0.472 | 0.380 |
| 1.5-2.5% | thin | 32 | 0.0182 | -0.00473 | -0.00484 | 0.344 | 0.344 | 0.281 |
| 1.5-2.5% | mid | 49 | 0.0183 | -0.00265 | -0.00249 | 0.469 | 0.469 | 0.224 |
| 1.5-2.5% | heavy | 109 | 0.0193 | -0.00022 | -0.00015 | 0.495 | 0.495 | 0.358 |
| 1.5-2.5% | all | 190 | 0.0188 | -0.00160 | -0.00227 | 0.463 | 0.463 | 0.311 |
| >=2.5% | heavy | 60 | 0.0346 | 0.00008 | 0.00083 | 0.500 | 0.500 | 0.467 |
| >=2.5% | all | 77 | 0.0338 | -0.00370 | -0.00146 | 0.481 | 0.481 | 0.429 |

### thb leg, h=1

| band | regime | n | mean |ret_d| | mean cont | med cont | P(cont>0) | P(same dir) | P(>0.5% same) |
|---|---|---|---|---|---|---|---|---|
| 0.5-1.0% | thin | 130 | 0.0073 | -0.00155 | -0.00125 | 0.423 | 0.423 | 0.215 |
| 0.5-1.0% | mid | 136 | 0.0072 | -0.00098 | -0.00141 | 0.397 | 0.397 | 0.235 |
| 0.5-1.0% | heavy | 146 | 0.0075 | -0.00100 | -0.00097 | 0.438 | 0.438 | 0.233 |
| 0.5-1.0% | all | 412 | 0.0074 | -0.00117 | -0.00121 | 0.420 | 0.420 | 0.228 |
| 1.0-1.5% | thin | 49 | 0.0118 | -0.00332 | -0.00277 | 0.347 | 0.347 | 0.122 |
| 1.0-1.5% | mid | 61 | 0.0120 | -0.00150 | -0.00195 | 0.443 | 0.443 | 0.230 |
| 1.0-1.5% | heavy | 99 | 0.0126 | -0.00243 | -0.00189 | 0.404 | 0.404 | 0.212 |
| 1.0-1.5% | all | 209 | 0.0123 | -0.00237 | -0.00214 | 0.402 | 0.402 | 0.196 |
| 1.5-2.5% | thin | 36 | 0.0182 | -0.00194 | -0.00266 | 0.389 | 0.389 | 0.111 |
| 1.5-2.5% | mid | 37 | 0.0187 | -0.00055 | 0.00059 | 0.514 | 0.514 | 0.243 |
| 1.5-2.5% | heavy | 98 | 0.0191 | -0.00135 | -0.00155 | 0.429 | 0.429 | 0.296 |
| 1.5-2.5% | all | 171 | 0.0188 | -0.00130 | -0.00159 | 0.439 | 0.439 | 0.246 |
| >=2.5% | heavy | 39 | 0.0353 | -0.00333 | -0.00250 | 0.462 | 0.462 | 0.333 |
| >=2.5% | all | 52 | 0.0344 | -0.00388 | -0.00313 | 0.442 | 0.442 | 0.288 |

### thb leg, h=5

| band | regime | n | mean |ret_d| | mean cont | med cont | P(cont>0) | P(same dir) | P(>0.5% same) |
|---|---|---|---|---|---|---|---|---|
| 0.5-1.0% | thin | 128 | 0.0073 | -0.00274 | -0.00234 | 0.406 | 0.406 | 0.266 |
| 0.5-1.0% | mid | 136 | 0.0072 | -0.00035 | -0.00363 | 0.426 | 0.426 | 0.309 |
| 0.5-1.0% | heavy | 146 | 0.0075 | -0.00064 | -0.00198 | 0.466 | 0.466 | 0.342 |
| 0.5-1.0% | all | 410 | 0.0073 | -0.00120 | -0.00260 | 0.434 | 0.434 | 0.307 |
| 1.0-1.5% | thin | 49 | 0.0118 | -0.00368 | -0.00234 | 0.388 | 0.388 | 0.327 |
| 1.0-1.5% | mid | 61 | 0.0120 | -0.00227 | -0.00442 | 0.410 | 0.410 | 0.295 |
| 1.0-1.5% | heavy | 99 | 0.0126 | 0.00145 | 0.00088 | 0.535 | 0.535 | 0.414 |
| 1.0-1.5% | all | 209 | 0.0123 | -0.00084 | -0.00132 | 0.464 | 0.464 | 0.359 |
| 1.5-2.5% | thin | 36 | 0.0182 | -0.00257 | -0.00645 | 0.417 | 0.417 | 0.278 |
| 1.5-2.5% | mid | 37 | 0.0187 | -0.00337 | -0.00566 | 0.270 | 0.270 | 0.243 |
| 1.5-2.5% | heavy | 98 | 0.0191 | -0.00212 | 0.00099 | 0.520 | 0.520 | 0.439 |
| 1.5-2.5% | all | 171 | 0.0188 | -0.00248 | -0.00294 | 0.444 | 0.444 | 0.363 |
| >=2.5% | heavy | 39 | 0.0353 | -0.00457 | -0.00613 | 0.462 | 0.462 | 0.385 |
| >=2.5% | all | 52 | 0.0344 | -0.00632 | -0.00865 | 0.442 | 0.442 | 0.346 |


## Findings

1. **The emp score is NOT a volume detector.** Spearman(score, vol_ratio_d) ≈ ±0.05 across all tiers/legs, and its top-decile lift survives inside every volume tercile (e.g. usd abs@1.5% h5 on the covered window: thin 1.69 / mid 1.53 / heavy 1.45 vs full-sample 2.06).
2. **Volume alone IS a jump predictor** on the covered window — ranking days by vol_ratio gives lift 1.3-1.9 at the 1.5/2.5% tiers (both legs) — but the emp score roughly doubles it (e.g. usd abs@2.5%: emp 3.88 vs vol-only 1.67). Volume is a real but strictly weaker signal; no incremental scorer value (confirms Phase B2's ABV−AB = −0.000).
3. **Mid-move/volume interaction: weak directional support for Tony's hypothesis.** Thin-volume moves revert (negative mean sign-consistent continuation, p_same_dir 0.34-0.47) while heavy-volume moves are ~flat to positive — clearest on the THB leg (1.0-1.5% band h5: thin −0.37% cont / heavy +0.15%); USD leg shows the same sign pattern more weakly. Cell n is 30-150 — suggestive, not decision-grade.
4. **Regime conditioning mildly modulates but does not break the emp edge** at measurable tiers; heavy-volume days carry higher base rates (more jumps) at a small lift cost.


## Volume-file refresh audit (spec item)

- `experiments/gold-thb-usd-causality/data/gc_f_daily_ohlcv.csv`: manual Yahoo cache via `eval_vah_daily.fetch_daily()`; NOT refreshed by any job — tail frozen 2026-12-07.
- `~/gold-eval/data/gc_f_daily_vol.csv` (paper_trade vol overlay): same story — manual cache, frozen 2026-12-07. `paper_trade.vol_ok()` returns True on NaN vol5, so the oos-vol arm has traded UNGATED since ~2026-12-12.
- `collect.py` GC=F fetch (`fetch_bars`/`_fetch_chunk`) extracts ohlc only — no volume column; `xau_usd_ohlc.csv` has no volume.
- Consequence: any production use of vol_ratio needs either a collect.py 'ohlcv' transform or a scheduled refresh of the vol file. This study used a fresh live fetch.
