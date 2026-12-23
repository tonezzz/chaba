# VI forensic flags — backtest (2026-12-13)

1377 TH obs across 78 symbols; 1065 with 12m forward returns.

Point-in-time: fundamentals filtered by 150d publication lag, flags computed by `vi-flags.score_name()` unchanged, joined to Phase-2 backtest forward returns.


## Worst severity vs forward returns

| severity | fwd_12 | fwd_6 | fwd_3 |
|---|---|---|---|
| none | n=638 avg=-3.2% xs=-14.1% hit=38% | n=684 avg=+0.3% xs=-5.8% hit=47% | n=704 avg=-0.1% xs=-2.7% hit=47% |
| medium | n=177 avg=+18.0% xs=+2.9% hit=54% | n=231 avg=+9.8% xs=+1.5% hit=58% | n=263 avg=+4.5% xs=-0.0% hit=55% |
| high | n=250 avg=+10.0% xs=-3.7% hit=51% | n=306 avg=+6.7% xs=-0.8% hit=53% | n=332 avg=+4.0% xs=+0.2% hit=49% |

## Flag count dose-response

| flags | fwd_12 | fwd_6 |
|---|---|---|
| 0 | n=638 avg=-3.2% xs=-14.1% hit=38% | n=684 avg=+0.3% xs=-5.8% hit=47% |
| 1 | n=260 avg=+14.3% xs=+0.9% hit=53% | n=312 avg=+8.0% xs=+0.4% hit=55% |
| 2 | n=118 avg=+15.4% xs=-0.3% hit=55% | n=162 avg=+8.7% xs=+0.3% hit=56% |
| 3 | n=28 avg=+7.3% xs=-8.0% hit=50% | n=36 avg=+7.5% xs=+0.1% hit=53% |
| 4 | n=21 avg=-3.9% xs=-17.1% hit=33% | n=27 avg=+4.4% xs=-2.2% hit=52% |

## Per-flag: flagged vs clean (fwd_12)

| flag | clean | flagged |
|---|---|---|
| accruals_gap | n=1033 avg=+3.1% xs=-9.1% hit=43% | n=32 avg=+13.5% xs=+0.2% hit=59% |
| fcf_conversion | n=968 avg=+2.4% xs=-9.6% hit=43% | n=97 avg=+13.6% xs=-0.6% hit=53% |
| wc_drift | n=1017 avg=+2.4% xs=-9.6% hit=43% | n=48 avg=+25.6% xs=+8.5% hit=65% |
| capex_trajectory | n=1065 avg=+3.4% xs=-8.8% hit=44% | — |
| div_coverage | n=797 avg=+2.1% xs=-9.9% hit=42% | n=268 avg=+7.2% xs=-5.6% hit=48% |
| leverage_trend | n=1022 avg=+3.5% xs=-8.6% hit=44% | n=43 avg=+0.7% xs=-13.6% hit=44% |
| earnings_volatility | n=885 avg=+1.1% xs=-10.3% hit=42% | n=180 avg=+14.7% xs=-1.7% hit=49% |

## Gating question — top-score half per date

Overall: n=530 avg=+7.8% xs=-4.5% hit=52%

| severity | fwd_12 | fwd_6 |
|---|---|---|
| none | n=357 avg=+3.6% xs=-8.0% hit=48% | n=395 avg=+3.9% xs=-2.5% hit=56% |
| medium | n=91 avg=+23.6% xs=+8.4% hit=60% | n=115 avg=+12.6% xs=+4.2% hit=69% |
| high | n=82 avg=+8.7% xs=-3.4% hit=58% | n=98 avg=+6.4% xs=-0.4% hit=60% |

## Per-year stability (fwd_12, by worst severity)


**2022**
| severity | fwd_12 |
|---|---|
| none | n=222 avg=-3.0% xs=-12.4% hit=40% |

**2023**
| severity | fwd_12 |
|---|---|
| none | n=225 avg=-6.4% xs=-18.6% hit=36% |
| medium | n=23 avg=+2.0% xs=-11.6% hit=48% |
| high | n=56 avg=+10.9% xs=-2.6% hit=50% |

**2024**
| severity | fwd_12 |
|---|---|
| none | n=122 avg=-16.5% xs=-18.4% hit=20% |
| medium | n=77 avg=-6.1% xs=-8.5% hit=31% |
| high | n=108 avg=-10.3% xs=-12.5% hit=37% |

**2025**
| severity | fwd_12 |
|---|---|
| none | n=69 avg=+30.6% xs=+2.6% hit=70% |
| medium | n=77 avg=+46.8% xs=+18.6% hit=79% |
| high | n=86 avg=+34.7% xs=+6.8% hit=70% |

**2026**
| severity | fwd_12 |
|---|---|
| none | — |
| medium | — |
| high | — |

## Caveats
- Flags run on ANNUAL series (~5 FY depth) — quarterly cross-checks thin out for early score dates.
- Survivorship-biased universe (same as Phase-2).
- fwd_12 obs shrink toward recent dates; per-year table shows declining n.
- 'excess' = mean(fwd - equal-weight TH bench) paired per obs.

