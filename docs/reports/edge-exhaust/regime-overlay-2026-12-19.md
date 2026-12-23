# Regime-overlay integration — edge-exhaust-signal-geometry (2026-12-19)

Card `signal-geom-regime-overlay` (OPS-1716). Machine-readable artifact: `regime-overlay-2026-12-19.json` (same dir).

## Books

### sector-mom12-bop
```json
{
 "n_months": 239,
 "freq": 12,
 "base": {
  "n": 239,
  "total_ret": 3.6269,
  "cagr": 0.08,
  "sharpe": 0.562,
  "maxdd": -0.3741,
  "mean_ret": 0.007483
 }
}
```

### sector-mom12-eop
```json
{
 "n_months": 239,
 "freq": 12,
 "base": {
  "n": 239,
  "total_ret": 3.583,
  "cagr": 0.0794,
  "sharpe": 0.548,
  "maxdd": -0.4407,
  "mean_ret": 0.007501
 }
}
```

### mai-dual-mom
```json
{
 "n_days": 2808,
 "freq": 252,
 "base": {
  "n": 2808,
  "total_ret": 0.7509,
  "cagr": 0.0516,
  "sharpe": 0.625,
  "maxdd": -0.209,
  "mean_ret": 0.000214
 }
}
```

### gold-overlay
```json
{
 "n_days": 3013,
 "freq": 252,
 "base": {
  "n": 3013,
  "total_ret": 1.6231,
  "cagr": 0.084,
  "sharpe": 0.687,
  "maxdd": -0.3241,
  "mean_ret": 0.000354
 }
}
```

### vi-paper:pit:v1abs
```json
{
 "n_quarters": 18,
 "freq": 4,
 "descriptive": true,
 "base": {
  "n": 18,
  "total_ret": -0.002,
  "cagr": -0.0004,
  "sharpe": 0.102,
  "maxdd": -0.362,
  "mean_ret": 0.005699
 }
}
```

### vi-paper:pit:rank
```json
{
 "n_quarters": 18,
 "freq": 4,
 "descriptive": true,
 "base": {
  "n": 18,
  "total_ret": 0.3643,
  "cagr": 0.0715,
  "sharpe": 0.49,
  "maxdd": -0.1594,
  "mean_ret": 0.020657
 }
}
```

## Cells (overlay vs canonical base)

| book | feature | overlay | verdict | slot | full_ret | base_ret | oos_ret | diff_t_oos | consist |
|---|---|---|---|---|---|---|---|---|---|
| sector-mom12-bop | - | base_ungated | neutral | reject | 4.3455 | 3.6269 | 0.1347 | 0.3 | consistent |
| sector-mom12-bop | specE | gate_replace | neutral | reject | 4.1959 | 3.6269 | -0.0421 | -0.4 | flip |
| sector-mom12-bop | specE | gate_and | neutral | reject | 5.068 | 3.6269 | 0.1153 | 0.05 | consistent |
| sector-mom12-bop | specE | volsize | neutral | reject | 3.9166 | 3.6269 | 0.0886 | -0.02 | flip |
| sector-mom12-bop | det_252 | gate_replace | neutral | reject | 2.5743 | 3.6269 | 0.0113 | -0.08 | consistent |
| sector-mom12-bop | det_252 | gate_and | neutral | reject | 2.9405 | 3.6269 | 0.283 | 1.09 | flip |
| sector-mom12-bop | det_252 | volsize | neutral | reject | 2.5294 | 3.6269 | 0.0373 | -0.77 | consistent |
| sector-mom12-bop | vg_h_252 | gate_replace | neutral | reject | 4.5063 | 3.6269 | 0.0426 | -0.07 | flip |
| sector-mom12-bop | vg_h_252 | gate_and | neutral | reject | 1.9432 | 3.6269 | 0.0054 | -0.49 | consistent |
| sector-mom12-bop | vg_h_252 | volsize | neutral | reject | 2.9195 | 3.6269 | 0.0892 | -0.02 | consistent |
| sector-mom12-bop | vg_deg_252 | gate_replace | neutral | reject | 4.8543 | 3.6269 | 0.0265 | -0.11 | flip |
| sector-mom12-bop | vg_deg_252 | gate_and | neutral | reject | 2.6128 | 3.6269 | 0.1989 | 0.76 | flip |
| sector-mom12-bop | vg_deg_252 | volsize | neutral | reject | 3.0393 | 3.6269 | 0.0775 | -0.22 | consistent |
| sector-mom12-bop | ord_rv | gate_replace | neutral | reject | 5.2231 | 3.6269 | 0.3279 | 0.69 | consistent |
| sector-mom12-bop | ord_rv | gate_and | neutral | reject | 2.1303 | 3.6269 | -0.0063 | -0.5 | consistent |
| sector-mom12-bop | ord_rv | volsize | neutral | reject | 3.39 | 3.6269 | 0.157 | 1.07 | flip |
| sector-mom12-bop | mtf_score | gate_replace | neutral | reject | 9.246 | 3.6269 | 0.0896 | 0.2 | consistent |
| sector-mom12-bop | mtf_score | gate_and | neutral | reject | 1.5282 | 3.6269 | 0.16 | 1.23 | flip |
| sector-mom12-bop | mtf_score | volsize | neutral | reject | 2.88 | 3.6269 | 0.0604 | -0.38 | consistent |
| sector-mom12-eop | - | base_ungated | neutral | reject | 3.2921 | 3.583 | -0.0813 | -0.0 | flip |
| sector-mom12-eop | specE | gate_replace | neutral | reject | 4.3545 | 3.583 | -0.1499 | -0.57 | flip |
| sector-mom12-eop | specE | gate_and | neutral | reject | 4.9738 | 3.583 | 0.0754 | 0.19 | consistent |
| sector-mom12-eop | specE | volsize | neutral | reject | 3.7759 | 3.583 | 0.0061 | -0.18 | consistent |
| sector-mom12-eop | det_252 | gate_replace | neutral | reject | 1.9241 | 3.583 | -0.1221 | -0.21 | consistent |
| sector-mom12-eop | det_252 | gate_and | neutral | reject | 2.9592 | 3.583 | 0.2279 | 1.2 | flip |
| sector-mom12-eop | det_252 | volsize | neutral | reject | 2.5359 | 3.583 | -0.0158 | -0.57 | consistent |
| sector-mom12-eop | vg_h_252 | gate_replace | neutral | reject | 3.6985 | 3.583 | -0.0991 | -0.4 | flip |
| sector-mom12-eop | vg_h_252 | gate_and | neutral | reject | 1.4078 | 3.583 | -0.1493 | -0.91 | consistent |
| sector-mom12-eop | vg_h_252 | volsize | neutral | reject | 2.8861 | 3.583 | 0.0322 | 0.2 | flip |
| sector-mom12-eop | vg_deg_252 | gate_replace | neutral | reject | 4.2489 | 3.583 | -0.0922 | -0.34 | flip |
| sector-mom12-eop | vg_deg_252 | gate_and | neutral | reject | 2.5073 | 3.583 | 0.1465 | 0.83 | flip |
| sector-mom12-eop | vg_deg_252 | volsize | neutral | reject | 3.0047 | 3.583 | 0.0203 | -0.01 | consistent |
| sector-mom12-eop | ord_rv | gate_replace | neutral | reject | 4.3736 | 3.583 | 0.1725 | 0.55 | flip |
| sector-mom12-eop | ord_rv | gate_and | neutral | reject | 2.0612 | 3.583 | -0.0388 | -0.32 | consistent |
| sector-mom12-eop | ord_rv | volsize | neutral | reject | 3.3167 | 3.583 | 0.0836 | 1.04 | flip |
| sector-mom12-eop | mtf_score | gate_replace | neutral | reject | 6.8699 | 3.583 | -0.1262 | -0.12 | flip |
| sector-mom12-eop | mtf_score | gate_and | neutral | reject | 1.5954 | 3.583 | 0.1189 | 1.6 | flip |
| sector-mom12-eop | mtf_score | volsize | neutral | reject | 2.8314 | 3.583 | 0.0027 | -0.27 | consistent |
| mai-dual-mom | specE | gate | neutral | reject | 0.4837 | 0.7509 | -0.158 | 1.27 | flip |
| mai-dual-mom | specE | volsize | neutral | reject | 0.6159 | 0.7509 | -0.154 | 1.28 | flip |
| mai-dual-mom | det_252 | gate | neutral | reject | 0.5985 | 0.7509 | -0.1162 | 0.99 | flip |
| mai-dual-mom | det_252 | volsize | neutral | reject | 0.5537 | 0.7509 | -0.1618 | 1.68 | flip |
| mai-dual-mom | vg_h_252 | gate | neutral | reject | 0.5273 | 0.7509 | -0.1073 | 1.68 | flip |
| mai-dual-mom | vg_h_252 | volsize | neutral | reject | 0.6029 | 0.7509 | -0.1614 | 1.74 | flip |
| mai-dual-mom | vg_deg_252 | gate | neutral | reject | 0.4542 | 0.7509 | -0.1864 | 0.0 | flat |
| mai-dual-mom | vg_deg_252 | volsize | neutral | reject | 0.6566 | 0.7509 | -0.1639 | 1.65 | flip |
| mai-dual-mom | ord_rv | gate | neutral | reject | 0.1423 | 0.7509 | -0.1575 | 0.93 | flip |
| mai-dual-mom | ord_rv | volsize | neutral | reject | 0.5396 | 0.7509 | -0.162 | 1.24 | flip |
| mai-dual-mom | mtf_score | gate | neutral | reject | 0.9822 | 0.7509 | -0.0884 | 0.96 | consistent |
| mai-dual-mom | mtf_score | volsize | neutral | reject | 0.5466 | 0.7509 | -0.1555 | 1.15 | flip |
| mai-dual-mom | te_dxy | gate | neutral | reject | 0.2688 | 0.7509 | -0.116 | 1.26 | flip |
| mai-dual-mom | te_dxy | te_tilt | neutral | reject | 0.7171 | 0.7509 | -0.1854 | 0.36 | flip |
| gold-overlay | specE | gate | neutral | reject | 0.5875 | 1.6231 | 0.5339 | -0.65 | consistent |
| gold-overlay | specE | volsize | hurts | reject | 1.3122 | 1.6231 | 0.5716 | -1.75 | consistent |
| gold-overlay | det_252 | gate | hurts | reject | 0.4722 | 1.6231 | 0.1429 | -2.19 | consistent |
| gold-overlay | det_252 | volsize | neutral | reject | 1.5442 | 1.6231 | 0.7482 | 0.7 | flip |
| gold-overlay | vg_h_252 | gate | hurts | reject | 0.5293 | 1.6231 | 0.1026 | -2.22 | consistent |
| gold-overlay | vg_h_252 | volsize | hurts | reject | 1.392 | 1.6231 | 0.5971 | -1.39 | consistent |
| gold-overlay | vg_deg_252 | gate | neutral | reject | 0.9893 | 1.6231 | 0.5108 | -0.61 | consistent |
| gold-overlay | vg_deg_252 | volsize | neutral | reject | 1.5782 | 1.6231 | 0.6485 | -0.37 | consistent |
| gold-overlay | ord_rv | gate | hurts | reject | -0.0973 | 1.6231 | 0.0373 | -1.8 | consistent |
| gold-overlay | ord_rv | volsize | hurts | reject | 1.2043 | 1.6231 | 0.5336 | -2.86 | consistent |
| gold-overlay | mtf_score | gate | neutral | reject | 1.0531 | 1.6231 | 0.6192 | -0.3 | consistent |
| gold-overlay | mtf_score | volsize | hurts | reject | 1.1476 | 1.6231 | 0.4305 | -2.27 | consistent |
| gold-overlay | te_dxy | gate | hurts | reject | 0.0846 | 1.6231 | 0.1296 | -1.45 | consistent |
| gold-overlay | te_dxy | te_tilt | hurts | reject | 1.514 | 1.6231 | 0.6278 | -2.23 | consistent |
| gold-overlay | te_xau | gate | hurts | reject | 0.1453 | 1.6231 | 0.0821 | -1.67 | consistent |
| gold-overlay | te_xau | te_tilt | neutral | reject | 1.556 | 1.6231 | 0.6527 | -0.32 | consistent |
| vi-paper:pit:v1abs | specE | gate | descriptive | n/a | -0.0038 | -0.002 | 0.0366 | -2.49 | flip |
| vi-paper:pit:v1abs | det_252 | gate | descriptive | n/a | 0.105 | -0.002 | 0.2952 | -1.59 | flip |
| vi-paper:pit:v1abs | vg_h_252 | gate | descriptive | n/a | 0.3458 | -0.002 | 0.3442 | -0.4 | flip |
| vi-paper:pit:v1abs | vg_deg_252 | gate | descriptive | n/a | 0.1839 | -0.002 | 0.2129 | -0.77 | flip |
| vi-paper:pit:v1abs | ord_rv | gate | descriptive | n/a | -0.0357 | -0.002 | 0.0905 | -1.76 | flip |
| vi-paper:pit:v1abs | mtf_score | gate | descriptive | n/a | -0.2084 | -0.002 | -0.0513 | -1.97 | flip |
| vi-paper:pit:rank | specE | gate | descriptive | n/a | 0.7162 | 0.3643 | 0.6156 | 1.1 | consistent |
| vi-paper:pit:rank | det_252 | gate | descriptive | n/a | 0.3221 | 0.3643 | 0.3987 | -0.97 | flip |
| vi-paper:pit:rank | vg_h_252 | gate | descriptive | n/a | 0.4884 | 0.3643 | 0.3429 | -0.91 | flip |
| vi-paper:pit:rank | vg_deg_252 | gate | descriptive | n/a | 0.2809 | 0.3643 | 0.1635 | -1.41 | flip |
| vi-paper:pit:rank | ord_rv | gate | descriptive | n/a | 0.4381 | 0.3643 | 0.3177 | -1.62 | flip |
| vi-paper:pit:rank | mtf_score | gate | descriptive | n/a | 0.3476 | 0.3643 | 0.3866 | -0.81 | flip |

## Findings

| book | improves | neutral | hurts | descriptive |
|---|---|---|---|---|
| sector-mom12-bop | 0 | 19 | 0 | 0 |
| sector-mom12-eop | 0 | 19 | 0 | 0 |
| mai-dual-mom | 0 | 14 | 0 | 0 |
| gold-overlay | 0 | 6 | 10 | 0 |
| vi-paper:pit:v1abs | 0 | 0 | 0 | 6 |
| vi-paper:pit:rank | 0 | 0 | 0 | 6 |

Non-neutral cells:
- `gold-overlay` / specE / volsize: **hurts** (slot=reject, OOS diff-t=-1.75, consistency=consistent)
- `gold-overlay` / det_252 / gate: **hurts** (slot=reject, OOS diff-t=-2.19, consistency=consistent)
- `gold-overlay` / vg_h_252 / gate: **hurts** (slot=reject, OOS diff-t=-2.22, consistency=consistent)
- `gold-overlay` / vg_h_252 / volsize: **hurts** (slot=reject, OOS diff-t=-1.39, consistency=consistent)
- `gold-overlay` / ord_rv / gate: **hurts** (slot=reject, OOS diff-t=-1.8, consistency=consistent)
- `gold-overlay` / ord_rv / volsize: **hurts** (slot=reject, OOS diff-t=-2.86, consistency=consistent)
- `gold-overlay` / mtf_score / volsize: **hurts** (slot=reject, OOS diff-t=-2.27, consistency=consistent)
- `gold-overlay` / te_dxy / gate: **hurts** (slot=reject, OOS diff-t=-1.45, consistency=consistent)
- `gold-overlay` / te_dxy / te_tilt: **hurts** (slot=reject, OOS diff-t=-2.23, consistency=consistent)
- `gold-overlay` / te_xau / gate: **hurts** (slot=reject, OOS diff-t=-1.67, consistency=consistent)

Notes: all overlay parameters (tercile edges, IS-worst-tercile pick, rv21 vol maps, TE tilt slopes) are fitted on the first 60% of each book's decision timeline and frozen; the last 40% is untouched OOS. Daily-book features are decision-aligned (close-t features shifted one day; mtf_score/TE already lagged) so no overlay conditions a return on same-close information. vi-paper legs are quarterly (n=18) and descriptive only. Verdicts use NW-t on the overlay-minus-base daily/monthly return diff plus IS/OOS sign consistency; |t|>=1 & consistent => improves/hurts.
