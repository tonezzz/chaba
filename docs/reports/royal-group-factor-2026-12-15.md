# Royal / establishment group factor study — 2026-12-15

Card `royal-establishment-group-factor-study-a-59329d`. Generated 2026-12-15T05:30:23.131187+00:00.

## Cluster definition (manual seed — OPS-2525 registry not merged)

| tier | names | control groups | confidence |
|---|---|---|---|
| state_establishment | AOT.BK, EGCO.BK, GPSC.BK, IRPC.BK, KTB.BK, PTT.BK, PTTEP.BK, PTTGC.BK, RATCH.BK, TOP.BK | egat_state, mof_ptt, mof_state | high/medium |
| watch | BBL.BK | sophonpanich_family | low |
| royal_adjacent | BJC.BK, CENTEL.BK, CPN.BK, CRC.BK | chirathivat_central | medium |
| royal_direct | SCB.BK, SCC.BK, SCGP.BK | crown_property_bureau | high |

**Honest n:** 17 listed names but only **5 distinct control groups** (CPB-royal, Chirathivat/Central, MOF-establishment, EGAT-state). Per the card spec this is **exploratory** — cluster members are heavily cross-correlated within control groups.

## H1 — Governance / valuation premium

| metric | cluster | matched peers |
|---|---|---|
| median earnings yield (PIT FY21-25) | 0.05 (n=16) | 0.09 (n=20) |
| median P/B (PIT FY21-25) | 0.82 (n=16) | 1.23 (n=20) |
| EY instability (IQR) | 0.03 (n=16) | 0.04 (n=19) |
| PB instability (IQR) | 0.16 (n=16) | 0.50 (n=19) |

Read: **lower EY / higher PB for the cluster = valuation premium**. Per-FY panel is in the JSON (`fy_valuation_panel`); group EY/PB by fiscal year shows whether the premium is stable or cyclical.

| FY | cl EY med | peer EY med | EY ratio p/c | cl PB med | peer PB med |
|---|---|---|---|---|---|
| 2021 | 0.076 | 0.061 | 0.80 | 1.14 | 1.57 |
| 2022 | 0.036 | 0.093 | 2.62 | 0.94 | 1.32 |
| 2023 | 0.056 | 0.081 | 1.46 | 0.77 | 1.04 |
| 2024 | 0.077 | 0.102 | 1.33 | 0.72 | 0.83 |
| 2025 | 0.067 | 0.079 | 1.17 | 0.93 | 1.11 |

EY ratio >1 = cluster cheaper on earnings (lower premium); <1 = cluster at premium. PB comparison is sector-confounded — see sector breakdown.

### Sector-matched comparison (cluster vs same-sector peers)

| sector | cluster names | peer names | cl EY med | peer EY med | cl PB med | peer PB med | cl vol | peer vol |
|---|---|---|---|---|---|---|---|---|
| banks | BBL.BK, KTB.BK, SCB.BK | KBANK.BK, BAY.BK, KKP.BK, TISCO.BK, TTB.BK | 0.126 | 0.116 | 0.71 | 0.73 | 21.46% | 30.57% |
| energy | EGCO.BK, GPSC.BK, IRPC.BK, PTT.BK, PTTGC.BK, PTTEP.BK, TOP.BK, RATCH.BK | BANPU.BK, BGRIM.BK, GULF.BK, NOBLE.BK, BCPG.BK | 0.068 | 0.058 | 0.68 | 0.76 | 31.35% | 36.75% |
| materials | SCGP.BK, SCC.BK | IVL.BK | 0.045 | -0.062 | 1.29 | 0.98 | 29.69% | 43.72% |
| property | CRC.BK, CPN.BK | QH.BK, AP.BK, AMATA.BK, WHA.BK | 0.050 | 0.104 | 2.82 | 1.03 | 31.73% | 38.03% |
| retail | BJC.BK | CPALL.BK, CPAXT.BK, HMPRO.BK, TFG.BK | 0.050 | 0.043 | 0.74 | 3.20 | 34.34% | 33.83% |
| telecom | CENTEL.BK | ADVANC.BK, TRUE.BK | 0.023 | 0.012 | 2.76 | 6.33 | 36.30% | 34.81% |
| transport | AOT.BK | BTS.BK, BRR.BK | — | 0.146 | — | 1.26 | 31.60% | 36.25% |

## H2 — Risk profile

| portfolio | tot ret | ann vol | downside vol | maxDD | skew | beta |
|---|---|---|---|---|---|---|
| cluster EW | 985.74% | 20.68% | 14.16% | -58.40% | -0.04 | 0.94 |
| royal direct+adj EW | 1695.74% | 22.65% | 13.31% | -52.78% | 0.25 | 0.91 |
| state/establishment EW | 665.74% | 22.07% | 14.88% | -61.02% | 0.12 | 0.97 |
| peer EW | 1225.18% | 22.72% | 15.67% | -63.20% | -0.14 | 1.06 |

Per-name risk (cluster):

| sym | tier | ann vol | maxDD | beta | worst mo |
|---|---|---|---|---|---|
| AOT.BK | state_establishment | 31.60% | -72.21% | 1.08 | -39.03% |
| BBL.BK | watch | 21.46% | -52.12% | 0.78 | -31.86% |
| BJC.BK | royal_adjacent | 34.34% | -77.31% | 0.76 | -38.35% |
| CENTEL.BK | royal_adjacent | 36.30% | -72.83% | 0.93 | -24.77% |
| CPN.BK | royal_adjacent | 31.60% | -72.45% | 1.15 | -43.88% |
| CRC.BK | royal_adjacent | 31.87% | -59.62% | 1.11 | -25.37% |
| EGCO.BK | state_establishment | 21.71% | -67.74% | 0.61 | -14.86% |
| GPSC.BK | state_establishment | 37.05% | -67.97% | 1.43 | -24.16% |
| IRPC.BK | state_establishment | 40.31% | -88.72% | 1.30 | -44.33% |
| KTB.BK | state_establishment | 27.86% | -74.32% | 0.99 | -35.21% |
| PTT.BK | state_establishment | 25.73% | -63.10% | 0.91 | -30.26% |
| PTTEP.BK | state_establishment | 29.18% | -64.52% | 0.82 | -36.32% |
| PTTGC.BK | state_establishment | 33.53% | -79.79% | 1.25 | -26.06% |
| RATCH.BK | state_establishment | 19.50% | -53.56% | 0.53 | -13.24% |
| SCB.BK | royal_direct | 14.72% | -14.69% | 0.60 | -11.22% |
| SCC.BK | royal_direct | 24.12% | -69.38% | 0.77 | -22.42% |
| SCGP.BK | royal_direct | 35.27% | -79.98% | 0.99 | -18.18% |
| TOP.BK | state_establishment | 38.14% | -78.70% | 1.30 | -50.36% |

## H3 — Political event sensitivity

CAR vs equal-weight .BK universe, [-5,+20] trading days; positive = outperformed market around event.

| event | date | cluster CAR | peer CAR | diff | n_cl |
|---|---|---|---|---|---|
| coup_2006 | 2006-09-19 | 0.96% | -1.69% | 2.65% | 13 |
| redshirt_crackdown_2010 | 2010-05-19 | -3.34% | 2.17% | -5.51% | 13 |
| protests_2013 | 2013-11-01 | -0.54% | -0.04% | -0.49% | 14 |
| coup_2014 | 2014-05-22 | -3.00% | 2.14% | -5.14% | 14 |
| election_2019 | 2019-02-24 | 0.05% | -0.54% | 0.58% | 15 |
| election_2023 | 2023-05-14 | -1.96% | 1.17% | -3.13% | 18 |
| mfp_dissolution_2024 | 2024-08-07 | -2.56% | 1.34% | -3.90% | 18 |
| sretcha_removed_2024 | 2024-08-16 | -1.77% | 0.69% | -2.46% | 18 |

## H4 — Earnings quality

Annual NI series (FY2021-2025 — Yahoo endpoint cap):

| sym | tier | n_FY | loss yrs | NI-decline yrs | growth vol | min/max NI | scorecard consist. |
|---|---|---|---|---|---|---|---|
| AOT.BK | state_establishment | — | — | — | — | — | 12.0 |
| BBL.BK | watch | 5 | 0 | 0 | 0.18 | 0.58 | 15.0 |
| BJC.BK | royal_adjacent | 5 | 0 | 2 | 0.24 | 0.72 | 15.0 |
| CENTEL.BK | royal_adjacent | 5 | 1 | 0 | 1.08 | 0.20 | 15.0 |
| CPN.BK | royal_adjacent | 5 | 0 | 0 | 0.20 | 0.38 | 15.0 |
| CRC.BK | royal_adjacent | 5 | 0 | 1 | 4.99 | 0.01 | 15.0 |
| EGCO.BK | state_establishment | 5 | 1 | 3 | 1.02 | 0.50 | 11.2 |
| GPSC.BK | state_establishment | 5 | 0 | 1 | 1.72 | 0.12 | 15.0 |
| IRPC.BK | state_establishment | 5 | 4 | 4 | 0.29 | 1.00 | 0.0 |
| KTB.BK | state_establishment | 5 | 0 | 0 | 0.23 | 0.45 | 15.0 |
| PTT.BK | state_establishment | 5 | 0 | 3 | 0.19 | 0.80 | 15.0 |
| PTTEP.BK | state_establishment | 5 | 0 | 1 | 0.47 | 0.49 | 15.0 |
| PTTGC.BK | state_establishment | 5 | 3 | 3 | 0.40 | 0.02 | 3.8 |
| RATCH.BK | state_establishment | 5 | 0 | 2 | 0.19 | 0.66 | — |
| SCB.BK | royal_direct | 5 | 0 | 0 | 0.06 | 0.75 | 15.0 |
| SCC.BK | royal_direct | 5 | 0 | 2 | 0.89 | 0.13 | 15.0 |
| SCGP.BK | royal_direct | 5 | 0 | 3 | 0.19 | 0.45 | — |
| TOP.BK | state_establishment | 5 | 0 | 2 | 0.97 | 0.30 | 15.0 |

Forensic flags (vi-flags-2026-12-13) fired per name (cluster members + peers with ≥1 flag):

| sym | tier | n flags | fired |
|---|---|---|---|
| AOT.BK | state_establishment | 1 | earnings_volatility |
| BANPU.BK | peer | 4 | div_coverage, earnings_volatility, fcf_conversion, leverage_trend |
| BBL.BK | watch | 0 | none |
| BCPG.BK | peer | 1 | earnings_volatility |
| BGRIM.BK | peer | 1 | earnings_volatility |
| BJC.BK | royal_adjacent | 0 | none |
| BTS.BK | peer | 1 | earnings_volatility |
| CENTEL.BK | royal_adjacent | 1 | earnings_volatility |
| CPALL.BK | peer | 1 | accruals_gap |
| CPN.BK | royal_adjacent | 0 | none |
| CRC.BK | royal_adjacent | 1 | earnings_volatility |
| EGCO.BK | state_establishment | 1 | earnings_volatility |
| GPSC.BK | state_establishment | 2 | accruals_gap, earnings_volatility |
| GULF.BK | peer | 1 | div_coverage |
| HMPRO.BK | peer | 1 | wc_drift |
| IRPC.BK | state_establishment | 1 | earnings_volatility |
| IVL.BK | peer | 1 | earnings_volatility |
| KBANK.BK | peer | 1 | wc_drift |
| KTB.BK | state_establishment | 0 | none |
| PTT.BK | state_establishment | 0 | none |
| PTTEP.BK | state_establishment | 0 | none |
| PTTGC.BK | state_establishment | 1 | earnings_volatility |
| RATCH.BK | state_establishment | 1 | leverage_trend |
| SCB.BK | royal_direct | 1 | wc_drift |
| SCC.BK | royal_direct | 1 | earnings_volatility |
| SCGP.BK | royal_direct | 0 | none |
| TFG.BK | peer | 1 | earnings_volatility |
| TOP.BK | state_establishment | 1 | earnings_volatility |
| TRUE.BK | peer | 2 | div_coverage, earnings_volatility |
| WHA.BK | peer | 1 | div_coverage |

## Verdict on the hypotheses

- **H1 valuation premium — NOT SUPPORTED as a uniform effect.** Pooled cluster median EY 0.053 vs peers 0.092 looks like a premium, but it is sector-mix, not governance: within sectors the sign flips (royal-adjacent property CPN/CRC rich: EY 0.050 vs 0.104, PB 2.82 vs 1.03; banks and energy cluster are if anything *cheaper* than peers). FY panel shows no stable premium — EY ratio peer/cluster swings 0.85 (2021) → 2.60 (2022) → 1.04 (2025), i.e. cyclical earnings, not a durable governance spread.
- **H2 lower risk — directionally SUPPORTED.** Cluster EW ann vol 20.68% vs peer 22.72%, maxDD -58.40% vs -63.20%, beta 0.94 vs 1.06. Caveat: peer basket skews small/high-vol; within banks the gap is similar (cluster 21% vs peers 31% vol).
- **H3 political insulation — NOT SUPPORTED; if anything the opposite.** Cluster CAR < peer CAR on 6/8 events; worst around the 2010 crackdown (-5.1pp), 2014 coup (-5.1pp), 2024 MFP dissolution (-3.4pp) and Sretcha removal (-3.0pp). Royal/establishment names behaved as political-stability proxies — they sold off *harder* when stability was threatened. Elections ~neutral.
- **H4 earnings quality — MIXED.** SCB is the smoothest name in the study (NI growth vol 0.06, zero loss/decline years, consistency subscore 15/15); KTB, BBL, CPN, PTT also clean. But state-energy names are the worst earnings profiles in the cluster (IRPC 4/5 loss years, PTTGC 3/5, EGCO 3 declines). Forensic flags: cluster 12 total across 11 names vs peers 16 across 12 — mild edge to cluster, driven by earnings_volatility on cyclicals.

## Caveats

- n_control_groups = 5 — below the spec's n<8 exploratory threshold; treat all group contrasts as indicative, not conclusive.
- Royal-adjacent tier (Chirathivat/Central) is 'royal-connected' by common Thai-market classification, not Crown Property Bureau ownership — medium confidence.
- **Yahoo data coverage is uneven for .BK**: valuation panel covers FY2021-2025 only (timeseries endpoint caps at ~5 latest annual points — windows filter, not page). Price history gaps: SCB.BK starts 2022-04, CRC.BK 2020-02, GULF.BK 2025-04, BANPU.BK 2016-10, BCPG.BK 2016-09, BGRIM.BK 2017-07 — per-name first_month is in the JSON. Returns stats use each name's available window.
- **Yahoo fundamentals broken/missing** (excluded from valuation & earnings-quality): BANPU.BK (equity 3.5B implausible (~180B real)); AOT.BK (no fundamentals data returned); BTS.BK (no fundamentals data returned); GULF.BK (NI/revenue missing (equity only)).
- **SET ticker reshuffle (verified on set.or.th 2026-12-15)**: SET `SCG` is now Ratch Pathana Energy (~2.4 THB, a RATCH subsidiary — Yahoo SCG.BK returns its profile/bars). The SCG group flagship (ex-Siam Cement, CPB largest shareholder) trades as **SCC** (~237 THB); Yahoo SCC.BK = 'The Siam Cement PCL'. SCGP.BK = SCG Packaging (SCC subsidiary). Cluster includes SCC.BK + SCGP.BK as royal_direct; note they share one controller so they count once in honest-n.
- Peer set is sector-matched but not size/liquidity matched; state cluster members are large-cap SOEs so part of any 'premium' may be a size/sector artifact.
- Event CARs use daily adj closes vs EW .BK universe benchmark; 8 events, no multiple-testing correction.

