# VI flags vs dividend cuts / earnings declines (2026-12-13)

1377 TH obs; 1143 with full forward-div window, 936 with forward NI.

Base cut+ suspend rate (dividend payers): **15.9%** (n=1008; classes {'cut': 138, 'suspended': 22, 'stable': 570, 'raised': 278}).

Base NI-decline rate: **27.8%** (n=936; {'decline': 260, 'ok': 676, 'na': 128}).


## Per-flag: dividend cut+suspend rate — flagged vs clean

| flag | flagged n / rate | clean n / rate |
|---|---|---|
| accruals_gap | 36 / 8.3% | 972 / 16.2% |
| fcf_conversion | 100 / 5.0% | 908 / 17.1% |
| wc_drift | 57 / 8.8% | 951 / 16.3% |
| capex_trajectory | 0 / — | 1008 / 15.9% |
| div_coverage | 254 / 19.3% | 754 / 14.7% |
| leverage_trend | 32 / 3.1% | 976 / 16.3% |
| earnings_volatility | 184 / 7.6% | 824 / 17.7% |

## Severity gradient — dividend cuts

| severity | n | cut+sus rate |
|---|---|---|
| none | 586 | 17.4% |
| medium | 191 | 9.4% |
| high | 231 | 17.3% |

## Flag-count dose — dividend cuts

| flags | n | cut+sus rate |
|---|---|---|
| 0 | 586 | 17.4% |
| 1 | 256 | 19.1% |
| 2 | 117 | 2.6% |
| 3 | 27 | 7.4% |
| 4 | 22 | 18.2% |

## Per-flag: NI decline rate — flagged vs clean

| flag | flagged n / rate | clean n / rate |
|---|---|---|
| accruals_gap | 32 / 18.8% | 904 / 28.1% |
| fcf_conversion | 90 / 20.0% | 846 / 28.6% |
| wc_drift | 50 / 24.0% | 886 / 28.0% |
| capex_trajectory | 0 / — | 936 / 27.8% |
| div_coverage | 216 / 37.0% | 720 / 25.0% |
| leverage_trend | 22 / 18.2% | 914 / 28.0% |
| earnings_volatility | 126 / 20.6% | 810 / 28.9% |

## Severity gradient — NI decline

| severity | n | decline rate |
|---|---|---|
| none | 590 | 28.5% |
| medium | 150 | 24.0% |
| high | 196 | 28.6% |

## Caveats

- Per-share div amounts as-declared: bonus issues/splits can mimic cuts (rare in SET).

- Cut/suspend events are rare — small cells, wide error bars; directional evidence only.

- 7 flags x 2 targets = multiple comparisons; treat single flag 'wins' skeptically.

- NI decline uses NEXT-FY NI vs last-PIT-eligible FY — captures deterioration, not guidance vs consensus.

