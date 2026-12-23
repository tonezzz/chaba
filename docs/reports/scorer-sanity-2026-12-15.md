# Scorer sanity audit — 2026-12-15

Post-score validator over committed scorecard reports (card scorer-sanity-harness-bounds-checks-dege-8bcbfb / OPS-2486). Read-only — audits `docs/reports` scorecards, never refetches. Severity: **error** (score outside [0,100]) > **degenerate** (IV/px, FCF yield, P/E, share-count or negative-equity contradictions) > **warn** (plausibility, drift, model-mismatch) > **info** > clean.

Reports audited: 6 — `vi-us-scores-2026-12-15.json` (vi-us, 2 names), `vi-us-scores-2026-12-14.json` (vi-us, 85 names), `vi-us-edgar-pilot-v1-2026-12-14.json` (vi-us, 12 names), `vi-us-edgar-pilot-v2-2026-12-14.json` (vi-us, 12 names), `2026-12-12-vi-score-phase0.json` (run1, 149 names), `2026-12-12-vi-score-phase0-run2.json` (run2, 148 names)

**211 names** — 157 flagged: 0 error, 48 degenerate, 109 warn; 219 cross-run drift pairs >5.0pts.

## ERROR (0)

| Sym | Sector | Flags |
|---|---|---|
| — | — | none |

## DEGENERATE (48)

| Sym | Sector | Flags |
|---|---|---|
| ABBV | Healthcare | `iv_px_band`[degenerate] iv/px=0.12x<0.2x (iv=35.9 px=290.7799987792969); `neg_equity_iv`[degenerate] equity=-3.27e+09<0 but iv=35.9>0 (DCF can't rescue negative equity); `iv_px_band`[degenerate] iv/px=0.12x<0.2x (iv=36.01 px=290.78); `neg_equity_iv`[degenerate] equity=-3.27e+09<0 but iv=36.01>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-3.27e+09<0 but iv=126>0 (DCF can't rescue negative equity); `version_drift`[warn] max |Δ|=10.7pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=51.6 |
| ABNB | Consumer Cyclical | `iv_px_band`[degenerate] iv/px=0.20x<0.2x (iv=37.58 px=189.61000061035156); `version_drift`[warn] max |Δ|=18.2pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=60.5 vs |
| AMAT | Technology | `iv_px_band`[degenerate] iv/px=0.13x<0.2x (iv=39.7 px=309.87); `version_drift`[warn] max |Δ|=21.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=69.5 vs |
| AMD | Technology | `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=19.88 px=420.2799987792969); `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=19.65 px=420.28); `iv_px_band`[degenerate] iv/px=0.12x<0.2x (iv=50.87 px=420.28); `version_drift`[warn] max |Δ|=16.7pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=46.6 |
| AMZN | Consumer Cyclical | `iv_px_band`[degenerate] iv/px=0.13x<0.2x (iv=32.06 px=252.39); `iv_px_band`[degenerate] iv/px=0.04x<0.2x (iv=8.895 px=252.39); `version_drift`[warn] max |Δ|=11.0pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=53.9 |
| AVGO | Technology | `iv_px_band`[degenerate] iv/px=0.09x<0.2x (iv=30.88 px=350.79998779296875); `pe_band`[degenerate] trailing_pe=289>200; `iv_px_band`[degenerate] iv/px=0.12x<0.2x (iv=43 px=350.8); `version_drift`[warn] max |Δ|=16.9pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=63.1 vs |
| AWC.BK | Consumer Cyclical | `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=0.153 px=3.2); `yoy_jump`[warn] fcf_history y2->3 2.69e+09->3.61e+08 (0.1x) |
| BANPU.BK | Utilities | `iv_px_band`[degenerate] iv/px=0.19x<0.2x (iv=2.41 px=12.5); `yoy_jump`[warn] fcf_history y1->2 2.23e+08->2.74e+09 (12.3x); `iv_px_band`[degenerate] iv/px=0.03x<0.2x (iv=0.4063 px=12.5); +1 info |
| BKNG | Consumer Cyclical | `iv_px_band`[degenerate] iv/px=14.6x>5.0x (iv=2272 px=155.47000122070312); `fcf_yield_band`[degenerate] fcf_yield=158%>100%; `div_yield_band`[degenerate] dividend_yield=24.6% outside [-5%,15%]; `neg_equity_iv`[degenerate] equity=-5.578e+09<0 but iv=2272>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-5.578e+09<0 but iv=152.7>0 (DCF can't rescue negative equity) |
| BTS.BK | — | `iv_px_band`[degenerate] iv/px=9.8x>5.0x (iv=16.43 px=1.68) |
| CRWD | Technology | `iv_px_band`[degenerate] iv/px=0.07x<0.2x (iv=15.06 px=231.4); `pe_band`[degenerate] trailing_pe=1928>200; `pe_neg_earnings`[degenerate] trailing_pe=1928.3>0 but earnings<0 (earnings_yield=-0.0005765569636365029, ni_a |
| DELTA.BK | Industrials | `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=9.244 px=169.0); `yoy_jump`[warn] fcf_history y2->3 1.72e+09->1.63e+10 (9.5x); `iv_px_band`[degenerate] iv/px=0.08x<0.2x (iv=13.12 px=169.0); `version_drift`[warn] max |Δ|=7.1pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=65.7  |
| EGCO.BK | Utilities | `iv_px_band`[degenerate] iv/px=0.09x<0.2x (iv=12.34 px=133.0); +1 info |
| EQIX | — | `iv_px_band`[degenerate] iv/px=0.01x<0.2x (iv=10.54 px=985.81) |
| FOX | Communication Services | `iv_px_band`[degenerate] iv/px=988663767.2x>5.0x (iv=6.163e+10 px=62.34000015258789); `fcf_yield_band`[degenerate] fcf_yield=7564575112%>100%; `div_yield_band`[degenerate] dividend_yield=1093535791.0% outside [-5%,15%]; `shares_bounds`[degenerate] shares=0.421 outside [1e+04,1e+11] — unit-scale bug (FOX shares=0.421 -> IV $61B |
| FOXA | Communication Services | `iv_px_band`[degenerate] iv/px=885663208.0x>5.0x (iv=6.163e+10 px=69.58999633789062); `fcf_yield_band`[degenerate] fcf_yield=6776485679%>100%; `div_yield_band`[degenerate] dividend_yield=979609498.0% outside [-5%,15%]; `shares_bounds`[degenerate] shares=0.421 outside [1e+04,1e+11] — unit-scale bug (FOX shares=0.421 -> IV $61B |
| GULF.BK | Utilities | `iv_px_band`[degenerate] iv/px=0.19x<0.2x (iv=11.02 px=59.0); `version_drift`[warn] max |Δ|=10.2pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=39.6; +1 info |
| GUNKUL.BK | — | `iv_px_band`[degenerate] iv/px=0.20x<0.2x (iv=0.8314 px=4.22) |
| HANA.BK | Technology | `iv_px_band`[degenerate] iv/px=0.19x<0.2x (iv=7.519 px=40.2); `yoy_jump`[warn] fcf_history y2->3 3.27e+08->3.81e+09 (11.6x); `version_drift`[warn] max |Δ|=7.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=58.7  |
| IRPC.BK | Energy | `pe_neg_earnings`[degenerate] trailing_pe=2.8>0 but earnings<0 (earnings_yield=-0.09449269346695076, ni_avg3=-; `iv_px_band`[degenerate] iv/px=6.9x>5.0x (iv=13.89 px=2.02) |
| ISRG | Healthcare | `iv_px_band`[degenerate] iv/px=0.15x<0.2x (iv=59.66 px=402.6700134277344); `iv_px_band`[degenerate] iv/px=0.16x<0.2x (iv=62.42 px=402.67); `version_drift`[warn] max |Δ|=8.3pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=60.7 vs  |
| JMART.BK | — | `iv_px_band`[degenerate] iv/px=0.16x<0.2x (iv=1.346 px=8.64) |
| KO | Consumer Defensive | `iv_px_band`[degenerate] iv/px=0.16x<0.2x (iv=15.39 px=94.18); `version_drift`[warn] max |Δ|=16.3pts across 6 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| LLY | Healthcare | `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=71.61 px=1374.8599853515625); `yoy_jump`[warn] fcf_history y3->4 4.14e+08->5.96e+09 (14.4x); `iv_px_band`[degenerate] iv/px=0.01x<0.2x (iv=17.25 px=1374.86); `iv_px_band`[degenerate] iv/px=0.06x<0.2x (iv=83.69 px=1374.86); `version_drift`[warn] max |Δ|=9.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.4  |
| LOW | Consumer Cyclical | `neg_equity_iv`[degenerate] equity=-9.917e+09<0 but iv=181.4>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-9.917e+09<0 but iv=170.5>0 (DCF can't rescue negative equity) |
| MCD | Consumer Cyclical | `neg_equity_iv`[degenerate] equity=-1.791e+09<0 but iv=140.3>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-1.79e+09<0 but iv=142.4>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-1.791e+09<0 but iv=127.3>0 (DCF can't rescue negative equity); `version_drift`[warn] max |Δ|=10.5pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=51.7 |
| MDT | Healthcare | `iv_px_band`[degenerate] iv/px=0.00x<0.2x (iv=4.857e-05 px=91.30000305175781); `pe_band`[degenerate] trailing_pe=24495633>200; `version_drift`[warn] max |Δ|=17.2pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=56.6 vs |
| MSFT | Technology | `iv_px_band`[degenerate] iv/px=0.10x<0.2x (iv=44.37 px=439.9100036621094); `version_drift`[warn] max |Δ|=15.4pts across 6 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| NOBLE.BK | Real Estate | `iv_px_band`[degenerate] iv/px=13.1x>5.0x (iv=15.45 px=1.18); `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; +1 info |
| ORLY | Consumer Cyclical | `neg_equity_iv`[degenerate] equity=-7.634e+08<0 but iv=31.42>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-7.634e+08<0 but iv=24.83>0 (DCF can't rescue negative equity) |
| PANW | Technology | `iv_px_band`[degenerate] iv/px=0.06x<0.2x (iv=25.04 px=439.82000732421875); `pe_band`[degenerate] trailing_pe=1096>200; `iv_px_band`[degenerate] iv/px=0.14x<0.2x (iv=62.62 px=439.82); `pe_band`[degenerate] trailing_pe=772>200; `version_drift`[warn] max |Δ|=14.8pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=43.7 vs |
| PLD | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; `iv_px_band`[degenerate] iv/px=0.19x<0.2x (iv=24.05 px=125.27999877929688); `version_drift`[warn] max |Δ|=15.3pts across 2 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| PLTR | Technology | `iv_px_band`[degenerate] iv/px=0.02x<0.2x (iv=4.264 px=179.8300018310547); `pe_band`[degenerate] trailing_pe=284>200; `iv_px_band`[degenerate] iv/px=0.06x<0.2x (iv=11.38 px=179.83) |
| PM | Consumer Defensive | `neg_equity_iv`[degenerate] equity=-9.994e+09<0 but iv=80.13>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-9.994e+09<0 but iv=85.52>0 (DCF can't rescue negative equity) |
| PTTGC.BK | Basic Materials | `pe_neg_earnings`[degenerate] trailing_pe=10.7>0 but earnings<0 (earnings_yield=-0.08581225630520888, ni_avg3=; `pe_neg_earnings`[degenerate] trailing_pe=10.5>0 but earnings<0 (earnings_yield=-0.08581225630520888, ni_avg3= |
| SBUX | Consumer Cyclical | `neg_equity_iv`[degenerate] equity=-7.669e+09<0 but iv=33.92>0 (DCF can't rescue negative equity); `neg_equity_iv`[degenerate] equity=-7.669e+09<0 but iv=40.84>0 (DCF can't rescue negative equity); `version_drift`[warn] max |Δ|=10.3pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=62.9 vs |
| SHOP | Technology | `iv_px_band`[degenerate] iv/px=0.08x<0.2x (iv=12.34 px=161.27999877929688); `iv_px_band`[degenerate] iv/px=0.13x<0.2x (iv=20.76 px=161.28) |
| SINGER.BK | — | `iv_px_band`[degenerate] iv/px=0.14x<0.2x (iv=1.47 px=10.4); `pe_neg_earnings`[degenerate] trailing_pe=15.3>0 but earnings<0 (earnings_yield=-0.12376457456068703, ni_avg3= |
| STA.BK | Basic Materials | `pe_neg_earnings`[degenerate] trailing_pe=15.2>0 but earnings<0 (earnings_yield=-0.0003747765392678676, ni_avg; `yoy_jump`[warn] fcf_history y2->3 -2.46e+09->-1.42e+10 (5.8x); `iv_px_band`[degenerate] iv/px=5.5x>5.0x (iv=95.29 px=17.2); `version_drift`[warn] max |Δ|=10.9pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=34.7 |
| STECON.BK | — | `iv_px_band`[degenerate] iv/px=0.02x<0.2x (iv=0.2836 px=14.8) |
| TRUE.BK | Communication Services | `pe_neg_earnings`[degenerate] trailing_pe=18.3>0 but earnings<0 (earnings_yield=-0.015321235489118271, ni_avg3; `yoy_jump`[warn] ni_history y1->2 -1.43e+09->-1.83e+10 (12.8x); `pe_neg_earnings`[degenerate] trailing_pe=18.5>0 but earnings<0 (earnings_yield=-0.015321235489118271, ni_avg3; `version_drift`[warn] max |Δ|=14.2pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=37.7 |
| TSLA | Consumer Cyclical | `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=19.11 px=349.1700134277344); `pe_band`[degenerate] trailing_pe=320>200; `iv_px_band`[degenerate] iv/px=0.05x<0.2x (iv=17.06 px=349.17); `pe_band`[degenerate] trailing_pe=384>200; `iv_px_band`[degenerate] iv/px=0.06x<0.2x (iv=19.67 px=349.17); `version_drift`[warn] max |Δ|=9.6pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=48.2  |
| TXN | Technology | `iv_px_band`[degenerate] iv/px=0.10x<0.2x (iv=28.43 px=275.8500061035156); `iv_px_band`[degenerate] iv/px=0.13x<0.2x (iv=35.61 px=275.85); `version_drift`[warn] max |Δ|=8.1pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=62.1 vs  |
| V | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `iv_px_band`[degenerate] iv/px=0.12x<0.2x (iv=53.17 px=429.3999938964844); `version_drift`[warn] max |Δ|=23.7pts across 9 run-pair(s); worst vi-us-scores-2026-12-14.json=54.0 vs |
| VRTX | Healthcare | `iv_px_band`[degenerate] iv/px=0.20x<0.2x (iv=103.2 px=521.38); `version_drift`[warn] max |Δ|=14.0pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=52.7 |
| WELL | — | `iv_px_band`[degenerate] iv/px=0.06x<0.2x (iv=14.47 px=251.32) |
| WHAUP.BK | — | `iv_px_band`[degenerate] iv/px=0.07x<0.2x (iv=0.4538 px=6.3) |
| WMT | Consumer Defensive | `iv_px_band`[degenerate] iv/px=0.19x<0.2x (iv=23.56 px=124.17); `version_drift`[warn] max |Δ|=8.1pts across 3 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json= |

## WARN (109)

| Sym | Sector | Flags |
|---|---|---|
| AAPL | Technology | `version_drift`[warn] max |Δ|=6.4pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=64.1  |
| AAV.BK | — | `yoy_jump`[warn] ni_history y2->3 4.66e+08->3.48e+09 (7.5x) |
| ABT | Healthcare | `version_drift`[warn] max |Δ|=13.0pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=60.4 |
| ACN | Technology | `version_drift`[warn] max |Δ|=11.5pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=77.0 vs |
| ADBE | Technology | `version_drift`[warn] max |Δ|=27.4pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=74.2 vs |
| ADP | Technology | `version_drift`[warn] max |Δ|=9.0pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=72.1 vs  |
| ADVANC.BK | Communication Services | `version_drift`[warn] max |Δ|=10.2pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=73.7 |
| AMATA.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; `version_drift`[warn] max |Δ|=13.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=74.1 |
| AMGN | Healthcare | `version_drift`[warn] max |Δ|=11.8pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=58.1 |
| AOT.BK | Industrials | `yoy_jump`[warn] fcf_history y2->3 5.27e+09->2.8e+10 (5.3x); `version_drift`[warn] max |Δ|=9.0pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=58.3  |
| AP.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec |
| AXP | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=8.0pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=58.0 vs  |
| BAC | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=29.8pts across 9 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| BAM.BK | Financial Services | `yoy_jump`[warn] fcf_history y3->4 1.33e+09->8.02e+09 (6.0x); `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=13.8pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=49.4 |
| BBL.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=5.9pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=61.3  |
| BCP.BK | — | `yoy_jump`[warn] ni_history y2->3 1.32e+10->2.18e+09 (0.2x) |
| BDMS.BK | Healthcare | `version_drift`[warn] max |Δ|=14.0pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=67.0 |
| BGRIM.BK | Utilities | `version_drift`[warn] max |Δ|=7.7pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=48.5 ; +1 info |
| BJC.BK | Industrials | `version_drift`[warn] max |Δ|=7.5pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=57.5  |
| BLK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=31.0pts across 3 run-pair(s); worst vi-us-scores-2026-12-14.json=47.5 vs |
| BRK-B | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=15.4pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=45.1 vs |
| BTG.BK | — | `yoy_jump`[warn] fcf_history y3->4 5.46e+08->1.17e+10 (21.4x) |
| CAT | Industrials | `version_drift`[warn] max |Δ|=13.5pts across 3 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| CCET.BK | — | `yoy_jump`[warn] fcf_history y3->4 7.74e+09->4.79e+08 (0.1x) |
| CENTEL.BK | Consumer Cyclical | `version_drift`[warn] max |Δ|=15.5pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=50.0 |
| COIN | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=20.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=43.4 vs |
| COST | Consumer Defensive | `revenue_assets`[warn] revenue/assets=3.4x>3.0x; `version_drift`[warn] max |Δ|=5.8pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=62.9  |
| CPALL.BK | Consumer Defensive | `version_drift`[warn] max |Δ|=13.0pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=65.7 |
| CPN.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; `version_drift`[warn] max |Δ|=16.2pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=69.5 |
| CRC.BK | Consumer Cyclical | `version_drift`[warn] max |Δ|=10.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=56.1 |
| CRM | Technology | `yoy_jump`[warn] ni_history y1->2 2.08e+08->4.14e+09 (19.9x); `version_drift`[warn] max |Δ|=25.6pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=63.3 |
| CSCO | Technology | `version_drift`[warn] max |Δ|=13.7pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=63.9 |
| CVX | Energy | `version_drift`[warn] max |Δ|=9.3pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=63.3 vs  |
| DE | Industrials | `version_drift`[warn] max |Δ|=11.5pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=58.2 vs |
| DHR | Healthcare | `version_drift`[warn] max |Δ|=14.3pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=54.3 |
| DIS | Communication Services | `version_drift`[warn] max |Δ|=14.0pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=59.0 vs |
| ERW.BK | Consumer Cyclical | `yoy_jump`[warn] fcf_history y1->2 4.86e+08->7.29e+05 (0.0x); `version_drift`[warn] max |Δ|=15.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=51.5 |
| FCX | — | `yoy_jump`[warn] fcf_history y2->3 4.55e+08->2.35e+09 (5.2x) |
| FPT.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec |
| GILD | Healthcare | `yoy_jump`[warn] ni_history y2->3 5.66e+09->4.8e+08 (0.1x); `yoy_jump`[warn] ni_history y3->4 4.8e+08->8.51e+09 (17.7x); `version_drift`[warn] max |Δ|=10.3pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=67.5 |
| GLOBAL.BK | Consumer Cyclical | `version_drift`[warn] max |Δ|=6.3pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=69.0  |
| GOOGL | Communication Services | `version_drift`[warn] max |Δ|=12.9pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=65.2 |
| GPSC.BK | Utilities | `version_drift`[warn] max |Δ|=7.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.4 ; +1 info |
| GS | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=12.0pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=49.1 |
| HD | Consumer Cyclical | `version_drift`[warn] max |Δ|=8.8pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=63.1  |
| HMPRO.BK | Consumer Cyclical | `version_drift`[warn] max |Δ|=10.5pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=72.9 |
| HON | Industrials | `version_drift`[warn] max |Δ|=33.7pts across 5 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| IBM | Technology | `version_drift`[warn] max |Δ|=12.0pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=63.2 vs |
| INTC | Technology | `version_drift`[warn] max |Δ|=9.6pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=31.0 vs  |
| INTU | Technology | `version_drift`[warn] max |Δ|=10.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=79.8 vs |
| ITC.BK | Consumer Defensive | `version_drift`[warn] max |Δ|=12.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=66.6 |
| IVL.BK | Basic Materials | `version_drift`[warn] max |Δ|=6.1pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=42.8  |
| JNJ | Healthcare | `version_drift`[warn] max |Δ|=17.1pts across 8 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| JPM | Financial Services | `yoy_jump`[warn] fcf_history y1->2 1.07e+11->1.3e+10 (0.1x); `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=26.4pts across 9 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| KBANK.BK | Financial Services | `yoy_jump`[warn] fcf_history y2->3 6.43e+08->6.88e+10 (106.9x); `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=6.0pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.6  |
| KKP.BK | Financial Services | `yoy_jump`[warn] fcf_history y1->2 -1.49e+09->-7.98e+09 (5.4x); `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis- |
| KLAC | Technology | `version_drift`[warn] max |Δ|=5.9pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=69.5 vs  |
| KTB.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=5.7pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.6  |
| LIN | Basic Materials | `version_drift`[warn] max |Δ|=12.6pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=58.3 vs |
| LRCX | Technology | `version_drift`[warn] max |Δ|=7.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=69.8 vs  |
| MA | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=23.0pts across 3 run-pair(s); worst vi-us-scores-2026-12-14.json=54.0 vs |
| META | Communication Services | `version_drift`[warn] max |Δ|=10.3pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=62.5 |
| MINT.BK | Consumer Cyclical | `version_drift`[warn] max |Δ|=12.6pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=60.3 |
| MRK | Healthcare | `yoy_jump`[warn] ni_history y1->2 1.45e+10->3.65e+08 (0.0x); `yoy_jump`[warn] ni_history y2->3 3.65e+08->1.71e+10 (46.9x); `version_drift`[warn] max |Δ|=7.1pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=72.5 vs  |
| MS | — | `yoy_jump`[warn] fcf_history y3->4 -2.1e+09->-2.08e+10 (9.9x) |
| MU | Technology | `version_drift`[warn] max |Δ|=10.9pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=66.5 vs |
| NEE | Utilities | `version_drift`[warn] max |Δ|=27.2pts across 9 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json; +1 info |
| NEM | — | `yoy_jump`[warn] ni_history y1->2 -4.29e+08->-2.49e+09 (5.8x); `yoy_jump`[warn] fcf_history y1->2 1.09e+09->9.7e+07 (0.1x); `yoy_jump`[warn] fcf_history y2->3 9.7e+07->2.96e+09 (30.5x) |
| NFLX | Communication Services | `version_drift`[warn] max |Δ|=14.6pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=65.3 vs |
| NKE | Consumer Cyclical | `version_drift`[warn] max |Δ|=8.2pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=70.3  |
| NOW | Technology | `version_drift`[warn] max |Δ|=15.6pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=61.1 vs |
| NVDA | Technology | `yoy_jump`[warn] ni_history y1->2 4.37e+09->2.98e+10 (6.8x); `yoy_jump`[warn] fcf_history y1->2 3.81e+09->2.7e+10 (7.1x); `version_drift`[warn] max |Δ|=15.4pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=67.7 |
| ORCL | — | `yoy_jump`[warn] fcf_history y3->4 -3.94e+08->-2.37e+10 (60.1x) |
| PEP | Consumer Defensive | `version_drift`[warn] max |Δ|=12.8pts across 2 run-pair(s); worst vi-us-scores-2026-12-14.json=64.3 vs |
| PFE | Healthcare | `yoy_jump`[warn] ni_history y1->2 3.14e+10->2.12e+09 (0.1x); `yoy_jump`[warn] fcf_history y1->2 2.6e+10->4.79e+09 (0.2x); `version_drift`[warn] max |Δ|=11.6pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=55.9 |
| PG | Consumer Defensive | `version_drift`[warn] max |Δ|=13.4pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=65.8 |
| PLANB.BK | Communication Services | `version_drift`[warn] max |Δ|=11.9pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=67.4 |
| PTT.BK | Energy | `yoy_jump`[warn] fcf_history y1->2 1.85e+10->2.04e+11 (11.1x) |
| PTTEP.BK | Energy | `version_drift`[warn] max |Δ|=5.3pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=80.4  |
| PYPL | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=31.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=59.9 vs |
| QCOM | Technology | `version_drift`[warn] max |Δ|=5.8pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=80.0 vs  |
| QH.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec |
| RCL.BK | Industrials | `yoy_jump`[warn] ni_history y1->2 2.46e+10->1.5e+09 (0.1x); `yoy_jump`[warn] ni_history y2->3 1.5e+09->9.17e+09 (6.1x); `yoy_jump`[warn] fcf_history y2->3 -8.9e+08->-6.94e+09 (7.8x) |
| REGN | Healthcare | `version_drift`[warn] max |Δ|=17.8pts across 3 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.2 |
| RTX | Industrials | `version_drift`[warn] max |Δ|=6.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=58.4 vs  |
| SCB.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=5.3pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=56.7  |
| SCC.BK | Industrials | `version_drift`[warn] max |Δ|=7.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=49.7  |
| SCHW | — | `yoy_jump`[warn] fcf_history y1->2 1.09e+09->1.89e+10 (17.4x); `yoy_jump`[warn] fcf_history y2->3 1.89e+10->2.05e+09 (0.1x) |
| SPALI.BK | Real Estate | `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; `version_drift`[warn] max |Δ|=9.4pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=60.5  |
| SPGI | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=27.7pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=49.9 vs |
| SYK | Healthcare | `version_drift`[warn] max |Δ|=11.1pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=65.6 vs |
| T | Communication Services | `version_drift`[warn] max |Δ|=6.6pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=65.8 vs  |
| TASCO.BK | — | `yoy_jump`[warn] fcf_history y2->3 3.74e+09->2.85e+08 (0.1x); `yoy_jump`[warn] fcf_history y3->4 2.85e+08->2.48e+09 (8.7x) |
| TCAP.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=7.9pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.5  |
| TFG.BK | — | `yoy_jump`[warn] fcf_history y2->3 7.32e+08->9.19e+09 (12.6x) |
| TISCO.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=7.6pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=61.2  |
| TLI.BK | Financial Services | `model_may_not_fit_sector`[warn] Financial Services: bank/insurer: deposits fund assets, FCF & net-debt legs mis-; `version_drift`[warn] max |Δ|=16.9pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=56.2 |
| TMO | Healthcare | `version_drift`[warn] max |Δ|=13.5pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=53.8 |
| TTB.BK | — | `yoy_jump`[warn] fcf_history y3->4 1.45e+10->1.08e+11 (7.5x) |
| UBER | Technology | `version_drift`[warn] max |Δ|=6.1pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=65.9 vs  |
| UNH | Healthcare | `version_drift`[warn] max |Δ|=13.0pts across 2 run-pair(s); worst 2026-12-12-vi-score-phase0.json=62.8 |
| UNP | Industrials | `version_drift`[warn] max |Δ|=11.8pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=59.3 vs |
| VGI.BK | — | `yoy_jump`[warn] ni_history y1->2 -6.49e+07->-3.49e+09 (53.8x) |
| VZ | Communication Services | `version_drift`[warn] max |Δ|=9.4pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=69.3 vs  |
| WFC | — | `yoy_jump`[warn] fcf_history y2->3 4.04e+10->3.04e+09 (0.1x) |
| WHA.BK | Real Estate | `yoy_jump`[warn] fcf_history y2->3 6.59e+09->7.94e+08 (0.1x); `model_may_not_fit_sector`[warn] Real Estate: REIT/property: FFO is the right basis; book + FCF legs mis-state ec; `version_drift`[warn] max |Δ|=8.2pts across 1 run-pair(s); worst 2026-12-12-vi-score-phase0.json=59.1  |
| XEL | — | `yoy_jump`[warn] fcf_history y2->3 -5.27e+08->-2.72e+09 (5.2x) |
| XOM | Energy | `version_drift`[warn] max |Δ|=15.5pts across 7 run-pair(s); worst vi-us-edgar-pilot-v2-2026-12-14.json |
| XYZ | Technology | `version_drift`[warn] max |Δ|=12.2pts across 1 run-pair(s); worst vi-us-scores-2026-12-14.json=54.4 vs |

## Version drift (>5pts between scorecard runs)

| Sym | Run A | Run B | Δ |
|---|---|---|---|
| HON | vi-us-edgar-pilot-v2-2026-12-14.json=49.7 | 2026-12-12-vi-score-phase0-run2.json=83.4 | -33.7 |
| PYPL | vi-us-scores-2026-12-14.json=59.9 | 2026-12-12-vi-score-phase0-run2.json=91.6 | -31.7 |
| BLK | vi-us-scores-2026-12-14.json=47.5 | 2026-12-12-vi-score-phase0-run2.json=78.5 | -31.0 |
| BAC | vi-us-edgar-pilot-v2-2026-12-14.json=33.2 | 2026-12-12-vi-score-phase0-run2.json=63.0 | -29.8 |
| SPGI | vi-us-scores-2026-12-14.json=49.9 | 2026-12-12-vi-score-phase0-run2.json=77.6 | -27.7 |
| ADBE | vi-us-scores-2026-12-14.json=74.2 | 2026-12-12-vi-score-phase0-run2.json=46.8 | +27.4 |
| NEE | vi-us-edgar-pilot-v2-2026-12-14.json=32.1 | 2026-12-12-vi-score-phase0-run2.json=59.3 | -27.2 |
| JPM | vi-us-edgar-pilot-v2-2026-12-14.json=36.1 | 2026-12-12-vi-score-phase0-run2.json=62.5 | -26.4 |
| ADBE | 2026-12-12-vi-score-phase0.json=72.8 | 2026-12-12-vi-score-phase0-run2.json=46.8 | +26.0 |
| CRM | 2026-12-12-vi-score-phase0.json=63.3 | 2026-12-12-vi-score-phase0-run2.json=88.9 | -25.6 |
| HON | vi-us-scores-2026-12-14.json=58.6 | 2026-12-12-vi-score-phase0-run2.json=83.4 | -24.8 |
| V | vi-us-scores-2026-12-14.json=54.0 | 2026-12-12-vi-score-phase0-run2.json=77.7 | -23.7 |
| HON | vi-us-edgar-pilot-v1-2026-12-14.json=59.9 | 2026-12-12-vi-score-phase0-run2.json=83.4 | -23.5 |
| MA | vi-us-scores-2026-12-14.json=54.0 | 2026-12-12-vi-score-phase0-run2.json=77.0 | -23.0 |
| BAC | vi-us-scores-2026-12-14.json=55.5 | vi-us-edgar-pilot-v2-2026-12-14.json=33.2 | +22.3 |
| AMAT | vi-us-scores-2026-12-14.json=69.5 | 2026-12-12-vi-score-phase0-run2.json=47.8 | +21.7 |
| NEE | vi-us-scores-2026-12-14.json=37.8 | 2026-12-12-vi-score-phase0-run2.json=59.3 | -21.5 |
| BAC | vi-us-edgar-pilot-v2-2026-12-14.json=33.2 | 2026-12-12-vi-score-phase0.json=54.4 | -21.2 |
| COIN | vi-us-scores-2026-12-14.json=43.4 | 2026-12-12-vi-score-phase0-run2.json=64.1 | -20.7 |
| BLK | 2026-12-12-vi-score-phase0.json=58.0 | 2026-12-12-vi-score-phase0-run2.json=78.5 | -20.5 |
| V | vi-us-edgar-pilot-v2-2026-12-14.json=57.4 | 2026-12-12-vi-score-phase0-run2.json=77.7 | -20.3 |
| NEE | vi-us-edgar-pilot-v1-2026-12-14.json=39.1 | 2026-12-12-vi-score-phase0-run2.json=59.3 | -20.2 |
| JPM | vi-us-scores-2026-12-14.json=54.5 | vi-us-edgar-pilot-v2-2026-12-14.json=36.1 | +18.4 |
| ABNB | vi-us-scores-2026-12-14.json=60.5 | 2026-12-12-vi-score-phase0-run2.json=78.7 | -18.2 |
| BAC | vi-us-edgar-pilot-v1-2026-12-14.json=45.1 | 2026-12-12-vi-score-phase0-run2.json=63.0 | -17.9 |
| REGN | 2026-12-12-vi-score-phase0.json=59.2 | 2026-12-12-vi-score-phase0-run2.json=77.0 | -17.8 |
| MDT | vi-us-scores-2026-12-14.json=56.6 | 2026-12-12-vi-score-phase0-run2.json=73.8 | -17.2 |
| JNJ | vi-us-edgar-pilot-v2-2026-12-14.json=59.3 | 2026-12-12-vi-score-phase0-run2.json=76.4 | -17.1 |
| AVGO | vi-us-scores-2026-12-14.json=63.1 | 2026-12-12-vi-score-phase0-run2.json=46.2 | +16.9 |
| TLI.BK | 2026-12-12-vi-score-phase0.json=56.2 | 2026-12-12-vi-score-phase0-run2.json=73.1 | -16.9 |
| AMD | 2026-12-12-vi-score-phase0.json=46.6 | 2026-12-12-vi-score-phase0-run2.json=63.3 | -16.7 |
| JPM | vi-us-edgar-pilot-v1-2026-12-14.json=45.8 | 2026-12-12-vi-score-phase0-run2.json=62.5 | -16.7 |
| KO | vi-us-edgar-pilot-v2-2026-12-14.json=57.9 | 2026-12-12-vi-score-phase0-run2.json=74.2 | -16.3 |
| CPN.BK | 2026-12-12-vi-score-phase0.json=69.5 | 2026-12-12-vi-score-phase0-run2.json=85.7 | -16.2 |
| NEE | vi-us-edgar-pilot-v2-2026-12-14.json=32.1 | 2026-12-12-vi-score-phase0.json=48.2 | -16.1 |
| JPM | vi-us-edgar-pilot-v2-2026-12-14.json=36.1 | 2026-12-12-vi-score-phase0.json=51.9 | -15.8 |
| V | vi-us-scores-2026-12-14.json=54.0 | vi-us-edgar-pilot-v1-2026-12-14.json=69.7 | -15.7 |
| CRM | vi-us-scores-2026-12-14.json=73.3 | 2026-12-12-vi-score-phase0-run2.json=88.9 | -15.6 |
| NOW | vi-us-scores-2026-12-14.json=61.1 | 2026-12-12-vi-score-phase0-run2.json=76.7 | -15.6 |
| CENTEL.BK | 2026-12-12-vi-score-phase0.json=50.0 | 2026-12-12-vi-score-phase0-run2.json=65.5 | -15.5 |
| XOM | vi-us-edgar-pilot-v2-2026-12-14.json=58.4 | 2026-12-12-vi-score-phase0-run2.json=73.9 | -15.5 |
| BRK-B | vi-us-scores-2026-12-14.json=45.1 | 2026-12-12-vi-score-phase0-run2.json=60.5 | -15.4 |
| ERW.BK | 2026-12-12-vi-score-phase0.json=51.5 | 2026-12-12-vi-score-phase0-run2.json=66.9 | -15.4 |
| MSFT | vi-us-edgar-pilot-v2-2026-12-14.json=59.3 | 2026-12-12-vi-score-phase0-run2.json=74.7 | -15.4 |
| NVDA | 2026-12-12-vi-score-phase0.json=67.7 | 2026-12-12-vi-score-phase0-run2.json=83.1 | -15.4 |
| AVGO | 2026-12-12-vi-score-phase0.json=61.5 | 2026-12-12-vi-score-phase0-run2.json=46.2 | +15.3 |
| PLD | vi-us-edgar-pilot-v2-2026-12-14.json=32.9 | 2026-12-12-vi-score-phase0.json=48.2 | -15.3 |
| PANW | vi-us-scores-2026-12-14.json=43.7 | 2026-12-12-vi-score-phase0-run2.json=58.5 | -14.8 |
| NFLX | vi-us-scores-2026-12-14.json=65.3 | 2026-12-12-vi-score-phase0-run2.json=79.9 | -14.6 |
| DHR | 2026-12-12-vi-score-phase0.json=54.3 | 2026-12-12-vi-score-phase0-run2.json=68.6 | -14.3 |
| TRUE.BK | 2026-12-12-vi-score-phase0.json=37.7 | 2026-12-12-vi-score-phase0-run2.json=51.9 | -14.2 |
| BDMS.BK | 2026-12-12-vi-score-phase0.json=67.0 | 2026-12-12-vi-score-phase0-run2.json=81.0 | -14.0 |
| DIS | vi-us-scores-2026-12-14.json=59.0 | 2026-12-12-vi-score-phase0-run2.json=73.0 | -14.0 |
| VRTX | 2026-12-12-vi-score-phase0.json=52.7 | 2026-12-12-vi-score-phase0-run2.json=66.7 | -14.0 |
| BAM.BK | 2026-12-12-vi-score-phase0.json=49.4 | 2026-12-12-vi-score-phase0-run2.json=63.2 | -13.8 |
| PLD | vi-us-edgar-pilot-v1-2026-12-14.json=46.7 | vi-us-edgar-pilot-v2-2026-12-14.json=32.9 | +13.8 |
| CSCO | 2026-12-12-vi-score-phase0.json=63.9 | 2026-12-12-vi-score-phase0-run2.json=77.6 | -13.7 |
| CAT | vi-us-edgar-pilot-v2-2026-12-14.json=60.3 | 2026-12-12-vi-score-phase0-run2.json=73.8 | -13.5 |
| TMO | 2026-12-12-vi-score-phase0.json=53.8 | 2026-12-12-vi-score-phase0-run2.json=67.3 | -13.5 |
| V | 2026-12-12-vi-score-phase0.json=64.2 | 2026-12-12-vi-score-phase0-run2.json=77.7 | -13.5 |
| … | | | 159 more in JSON |

## Gate-passer audit

Names passing a scorecard gate, with their sanity verdict:

| Sym | Gate (report) | Score(s) | Worst |
|---|---|---|---|
| AMATA.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=74.1, 2026-12-12-vi-score-phase0-run2.json=87.5 | warn |
| BBL.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=61.3, 2026-12-12-vi-score-phase0-run2.json=67.2 | warn |
| BJC.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=57.5, 2026-12-12-vi-score-phase0-run2.json=65.0 | warn |
| BKNG | vi-us-scores-2026-12-14.json | vi-us-scores-2026-12-14.json=69.6, 2026-12-12-vi-score-phase0-run2.json=70.4 | degenerate |
| CK.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0-run2.json=68.8 | clean |
| CMCSA | 2026-12-12-vi-score-phase0-run2.json, vi-us-scores-2026-12-14.json | vi-us-scores-2026-12-14.json=82.3, 2026-12-12-vi-score-phase0-run2.json=83.3 | clean |
| CPN.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=69.5, 2026-12-12-vi-score-phase0-run2.json=85.7 | warn |
| CRC.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=56.1, 2026-12-12-vi-score-phase0-run2.json=66.5 | warn |
| CRM | 2026-12-12-vi-score-phase0-run2.json | vi-us-scores-2026-12-14.json=73.3, 2026-12-12-vi-score-phase0.json=63.3, 2026-12-12-vi-score-phase0-run2.json=88.9 | warn |
| FOX | vi-us-scores-2026-12-15.json | vi-us-scores-2026-12-15.json=83.9 | degenerate |
| FOXA | vi-us-scores-2026-12-15.json | vi-us-scores-2026-12-15.json=79.5 | degenerate |
| FPT.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0-run2.json=65.8 | warn |
| GLOBAL.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=69.0, 2026-12-12-vi-score-phase0-run2.json=75.3 | warn |
| GPSC.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=59.4, 2026-12-12-vi-score-phase0-run2.json=66.8 | warn |
| INTU | 2026-12-12-vi-score-phase0-run2.json | vi-us-scores-2026-12-14.json=79.8, 2026-12-12-vi-score-phase0-run2.json=90.5 | warn |
| MINT.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=60.3, 2026-12-12-vi-score-phase0-run2.json=72.9 | warn |
| PTT.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=72.7, 2026-12-12-vi-score-phase0-run2.json=76.2 | warn |
| PYPL | 2026-12-12-vi-score-phase0-run2.json | vi-us-scores-2026-12-14.json=59.9, 2026-12-12-vi-score-phase0-run2.json=91.6 | warn |
| QH.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0-run2.json=72.4 | warn |
| SYNTEC.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0-run2.json=80.3 | clean |
| T | 2026-12-12-vi-score-phase0-run2.json, vi-us-scores-2026-12-14.json | vi-us-scores-2026-12-14.json=65.8, 2026-12-12-vi-score-phase0-run2.json=72.4 | warn |
| TOA.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0-run2.json=93.3 | clean |
| TOP.BK | 2026-12-12-vi-score-phase0-run2.json | 2026-12-12-vi-score-phase0.json=68.7, 2026-12-12-vi-score-phase0-run2.json=70.0 | clean |

## Sector model-fit

| Sector rule | Fit | Note |
|---|---|---|
| `financial services` | mismatch | bank/insurer: deposits fund assets, FCF & net-debt legs mis-specified; IV should use earnings leg only |
| `financials` | mismatch | bank/insurer: deposits fund assets, FCF & net-debt legs mis-specified; IV should use earnings leg only |
| `real estate` | mismatch | REIT/property: FFO is the right basis; book + FCF legs mis-state economics (vi-us-score excludes REITs for this reason) |
| `utilities` | degraded | regulated capex under-tagged in fundamentals feeds -> FCF leg runs low; score accepted-degraded |
