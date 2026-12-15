# VI-US scores — 2026-12-15

Advisory VI-US extension scorecard (card vi-us-build-edgar-adapter-universe-secto-3c0d75). Fundamentals: SEC EDGAR companyfacts; prices: Yahoo chart; sector/shares/insider fill: Yahoo quoteSummary. Scored through the **unmodified** `vi-score.py` score()/intrinsic_value() — master scorer is canonical (run-2 used a dispatch-variant scorer; comparisons are directional only). **No gate/selection changes; no US names in the paper book.**

Scored 1189 names (tier-t4 widest universe (89 incumbent + S&P500/NDX100 + S&P400 + S&P600 liquidity-passed) — 6+2 parallel chunks merged); 85 excluded (REITs), 2 errors; **50 pass the gate** (score≥60 AND px ≤ 0.77×IV, degenerate-flagged names ineligible); 158 degenerate.

## Sector overrides applied (v1)

- **Financials**: balance_sheet + moat_proxies neutralized to 0.5; IV = earnings leg only (bank net-debt/FCF legs are mis-specified).
- **REITs**: excluded — FFO basis not modeled in v1.
- **Utilities**: scored as-is, flagged degraded FCF leg (regulated capex under-tagged in EDGAR).

## Gate-passing names

| Sym | Sector | Score | Px | IV | P/IV | ROE | Div yld | NetD/EBITDA | Shares src |
|---|---|---|---|---|---|---|---|---|---|
| MLI | Industrials | 83 | 50.66 | 79.92 | 0.63 | 23.8% | 1.9% | -1.3 | xbrl_wavg |
| CMCSA | Communication Services | 82 | 26.11 | 66.22 | 0.39 | 20.6% | 5.1% | -0.1 | xbrl_wavg |
| GAP | Consumer Cyclical | 82 | 19.98 | 26.81 | 0.75 | 21.5% | 3.2% | -0.7 | xbrl_wavg |
| INGR | Consumer Defensive | 81 | 85.76 | 147.46 | 0.58 | 17.1% | 3.8% | 0.7 | xbrl_wavg |
| CALM | Consumer Defensive | 80 | 66.28 | 169.05 | 0.39 | 12.0% | 7.3% | -0.2 | xbrl_wavg |
| LEN | Consumer Cyclical | 80 | 72.88 | 135.61 | 0.54 | 9.5% | 2.8% | 0.7 | xbrl_wavg |
| HOG | Consumer Cyclical | 79 | 28.15 | 58.93 | 0.48 | 10.8% | 2.5% | 1.2 | xbrl_wavg |
| LULU | Consumer Cyclical | 77 | 93.58 | 165.95 | 0.56 | 31.8% | — | -0.3 | xbrl_wavg |
| CRI | Consumer Cyclical | 77 | 32.23 | 68.57 | 0.47 | 9.9% | 4.9% | 0.4 | xbrl_wavg |
| LEA | Consumer Cyclical | 77 | 95.27 | 134.70 | 0.71 | 8.7% | 3.2% | 1.0 | xbrl_wavg |
| FISV | Unknown | 76 | 48.45 | 83.95 | 0.58 | 13.5% | — | 0.4 | xbrl_wavg |
| UFPI | Basic Materials | 76 | 75.73 | 102.60 | 0.74 | 9.6% | 1.9% | -1.9 | xbrl_wavg |
| CTVA | Basic Materials | 76 | 7.77 | 19.12 | 0.41 | 4.5% | 9.0% | -0.1 | xbrl_wavg |
| SIRI | Communication Services | 76 | 31.84 | 45.85 | 0.69 | 7.0% | 3.2% | -0.0 | xbrl_wavg |
| CRC | Energy | 76 | 39.45 | 70.99 | 0.56 | 9.9% | 3.9% | 1.0 | xbrl_wavg |
| LKQ | Consumer Cyclical | 75 | 18.74 | 41.36 | 0.45 | 9.3% | 6.4% | -0.2 | xbrl_wavg |
| DVN | Energy | 75 | 40.50 | 65.71 | 0.62 | 17.0% | 2.4% | 1.3 | xbrl_wavg |
| HUBG | Industrials | 74 | 20.24 | 48.98 | 0.41 | 6.3% | 2.4% | 0.8 | xbrl_wavg |
| SON | Consumer Cyclical | 74 | 46.23 | 62.47 | 0.74 | 27.8% | 4.5% | 2.6 | xbrl_wavg |
| LAD | Consumer Cyclical | 74 | 294.40 | 490.64 | 0.60 | 12.4% | 0.7% | 1.2 | xbrl_wavg |
| INSW | Energy | 74 | 92.34 | 123.13 | 0.75 | 15.3% | 3.2% | 0.9 | xbrl_wavg |
| GPOR | Energy | 73 | 143.38 | 422.99 | 0.34 | 23.3% | — | 0.9 | xbrl_wavg |
| BBWI | Consumer Cyclical | 73 | 15.69 | 49.69 | 0.32 | -50.7% | 5.1% | 2.0 | xbrl_wavg |
| KBH | Consumer Cyclical | 73 | 41.69 | 114.00 | 0.37 | 11.0% | 2.4% | -0.9 | xbrl_wavg |
| SMCI | Technology | 73 | 21.20 | 30.26 | 0.70 | 15.4% | — | -2.5 | xbrl_wavg |
| VSNT | Communication Services | 71 | 36.47 | 131.72 | 0.28 | 8.9% | 2.1% | 2.4 | xbrl_wavg |
| FBIN | Industrials | 70 | 46.61 | 64.46 | 0.72 | 28.7% | 2.1% | 4.4 | xbrl_wavg |
| MTDR | Energy | 69 | 42.58 | 95.20 | 0.45 | 13.4% | 3.1% | 1.4 | xbrl_wavg |
| OVV | Energy | 67 | 54.63 | 79.69 | 0.69 | 11.1% | 2.2% | 1.8 | xbrl_wavg |
| ABG | Consumer Cyclical | 66 | 206.72 | 370.46 | 0.56 | 12.6% | — | 3.4 | xbrl_wavg |
| T | Communication Services | 66 | 22.55 | 31.38 | 0.72 | 17.4% | 5.1% | 2.8 | xbrl_wavg |
| SNDK | Technology | 66 | 86.20 | 280.18 | 0.31 | 72.7% | — | -0.4 | xbrl_wavg |
| AMR | Basic Materials | 65 | 132.70 | 310.66 | 0.43 | -4.0% | 0.0% | -3.2 | xbrl_wavg |
| OXY | Energy | 65 | 49.13 | 75.67 | 0.65 | 13.0% | 3.2% | 1.9 | xbrl_wavg |
| PIPR | Financial Services | 65 | 56.10 | 150.32 | 0.37 | 20.5% | 11.4% | -2.4 | xbrl_wavg |
| PZZA | Consumer Cyclical | 64 | 17.10 | 28.35 | 0.60 | -6.9% | 10.9% | 3.8 | xbrl_wavg |
| SLM | Financial Services | 64 | 14.76 | 43.68 | 0.34 | 30.4% | 3.5% | 1.6 | xbrl_wavg |
| APTV | Consumer Cyclical | 63 | 35.70 | 89.20 | 0.40 | 1.8% | — | 2.7 | xbrl_wavg |
| SYF | Financial Services | 63 | 61.55 | 118.30 | 0.52 | 21.2% | 1.9% | 0.0 | xbrl_wavg |
| APA | Energy | 62 | 39.61 | 67.56 | 0.59 | 23.5% | 2.5% | -0.1 | xbrl_wavg |
| OGN | Healthcare | 62 | 13.94 | 33.78 | 0.41 | 24.9% | 2.4% | 19.0 | xbrl_wavg |
| GPK | Consumer Cyclical | 62 | 10.86 | 28.99 | 0.37 | 13.3% | 3.9% | 4.3 | xbrl_wavg |
| JEF | Financial Services | 62 | 38.95 | 72.61 | 0.54 | 15.8% | 4.3% | 3.8 | xbrl_wavg |
| CHTR | Communication Services | 62 | 174.55 | 376.72 | 0.46 | 31.1% | — | 4.4 | xbrl_wavg |
| MGY | Energy | 62 | 21.13 | 27.70 | 0.76 | 16.3% | 2.9% | 0.1 | xbrl_wavg |
| TROW | Financial Services | 62 | 94.91 | 129.17 | 0.73 | 19.2% | 5.5% | -1.4 | xbrl_wavg |
| LBRT | Energy | 61 | 10.74 | 17.39 | 0.62 | 7.1% | 3.1% | 0.4 | xbrl_wavg |
| CNH | Industrials | 61 | 11.59 | 15.34 | 0.76 | 6.6% | 2.3% | -3.3 | xbrl_wavg |
| MTG | Financial Services | 60 | 25.44 | 44.85 | 0.57 | 14.3% | 2.2% | 0.3 | xbrl_wavg |
| BFH | Financial Services | 60 | 83.20 | 151.36 | 0.55 | 15.6% | 1.0% | 1.2 | xbrl_wavg |

## Top 25 by score

| Sym | Sector | Score | Gate | Px | IV | P/IV | ROE | ND/EBITDA |
|---|---|---|---|---|---|---|---|---|
| PPC | Consumer Defensive | 85 | — | 28.96 | 49.73 | 0.58 | 29.4% | 1.2 |
| FOX | Communication Services | 84 | — | 62.34 | 61633299400.52 | 0.00 | 14.5% | 1.4 |
| MLI | Industrials | 83 | PASS | 50.66 | 79.92 | 0.63 | 23.8% | -1.3 |
| CMCSA | Communication Services | 82 | PASS | 26.11 | 66.22 | 0.39 | 20.6% | -0.1 |
| NEU | Basic Materials | 82 | — | 695.29 | 644.34 | 1.08 | 23.5% | 1.2 |
| GAP | Consumer Cyclical | 82 | PASS | 19.98 | 26.81 | 0.75 | 21.5% | -0.7 |
| ASO | Consumer Cyclical | 81 | — | 58.06 | 61.50 | 0.94 | 17.4% | 0.2 |
| INGR | Consumer Defensive | 81 | PASS | 85.76 | 147.46 | 0.58 | 17.1% | 0.7 |
| QCOM | Technology | 81 | — | 148.35 | 130.08 | 1.14 | 44.8% | 1.0 |
| M | Consumer Cyclical | 80 | — | 18.49 | 21.85 | 0.85 | 13.2% | 0.9 |
| HPQ | Technology | 80 | — | 27.52 | 39.75 | 0.69 | 460.2% | 1.5 |
| CALM | Consumer Defensive | 80 | PASS | 66.28 | 169.05 | 0.39 | 12.0% | -0.2 |
| INTU | Technology | 80 | — | 276.06 | 195.94 | 1.41 | 24.0% | 0.7 |
| MMS | Industrials | 80 | — | 65.08 | 73.74 | 0.88 | 21.5% | 2.0 |
| HRB | Consumer Cyclical | 80 | — | 48.01 | 71.49 | 0.67 | 624.4% | 0.5 |
| LEN | Consumer Cyclical | 80 | PASS | 72.88 | 135.61 | 0.54 | 9.5% | 0.7 |
| FOXA | Communication Services | 80 | — | 69.59 | 61633299400.52 | 0.00 | 14.5% | 1.4 |
| UHS | Healthcare | 79 | — | 178.03 | 184.48 | 0.97 | 20.5% | 2.1 |
| KFY | Industrials | 79 | — | 67.92 | 63.87 | 1.06 | 14.2% | -1.4 |
| GNTX | Consumer Cyclical | 79 | — | 19.67 | 25.47 | 0.77 | 15.5% | -0.3 |
| ALV | Consumer Cyclical | 79 | — | 118.50 | 99.39 | 1.19 | 28.6% | 1.2 |
| HOG | Consumer Cyclical | 79 | PASS | 28.15 | 58.93 | 0.48 | 10.8% | 1.2 |
| HRMY | Healthcare | 79 | — | 34.75 | 35.22 | 0.99 | 18.2% | -2.7 |
| MZTI | Consumer Defensive | 79 | — | 112.99 | 89.92 | 1.26 | 18.2% | -0.1 |
| LDOS | Technology | 79 | — | 140.07 | 106.26 | 1.32 | 29.5% | 0.1 |

## Degenerate-score flags (OPS-2440)

Pre-registered sanity thresholds: iv/px >5x or <0.1x, |ROE|>100%, div_yield>15%. Flagged names are marked, not silently scored; `gate_eligible` is False for them.

| Sym | Sector | Score | Reasons |
|---|---|---|---|
| PPC | Consumer Defensive | 85 | div_yield=28.9%>15% |
| FOX | Communication Services | 84 | iv/px=988663767.2>5; div_yield=1093535791.0%>15% |
| HPQ | Technology | 80 | |roe|=460%>100% |
| HRB | Consumer Cyclical | 80 | |roe|=624%>100% |
| FOXA | Communication Services | 80 | iv/px=885663208.0>5; div_yield=979609498.0%>15% |
| TPR | Consumer Cyclical | 75 | |roe|=221%>100% |
| EXPE | Consumer Cyclical | 75 | |roe|=101%>100% |
| GDDY | Technology | 74 | |roe|=407%>100% |
| GFF | Industrials | 74 | |roe|=105%>100% |
| KMB | Consumer Defensive | 72 | |roe|=135%>100% |
| CHH | Consumer Cyclical | 72 | |roe|=204%>100% |
| LVS | Consumer Cyclical | 71 | |roe|=102%>100% |
| AAPL | Technology | 70 | |roe|=118%>100% |
| CLX | Consumer Defensive | 70 | |roe|=187%>100% |
| BKNG | Consumer Cyclical | 70 | iv/px=15.0>5; div_yield=25.3%>15% |
| RH | Consumer Cyclical | 70 | |roe|=206%>100% |
| MO | Consumer Defensive | 69 | |roe|=-198%>100% |
| AN | Consumer Cyclical | 69 | iv/px=0.07<0.1 |
| DVA | Healthcare | 69 | |roe|=-166%>100% |
| HD | Consumer Cyclical | 69 | |roe|=111%>100% |
| EAT | Consumer Cyclical | 68 | |roe|=110%>100% |
| ERIE | Financial Services | 68 | iv/px=25.5>5; div_yield=85.0%>15% |
| FTDR | Consumer Cyclical | 68 | |roe|=105%>100% |
| MAS | Industrials | 68 | |roe|=-438%>100% |
| WEN | Consumer Cyclical | 68 | |roe|=141%>100% |
| CL | Consumer Defensive | 68 | |roe|=3948%>100% |
| AAON | Industrials | 67 | iv/px=0.05<0.1 |
| AA | Basic Materials | 66 | iv/px=0.09<0.1 |
| MCK | Healthcare | 66 | |roe|=-219%>100% |
| STX | Technology | 66 | |roe|=147%>100% |
| PM | Consumer Defensive | 66 | |roe|=-114%>100% |
| PR | Energy | 65 | iv/px=0.00<0.1 |
| HCA | Healthcare | 65 | |roe|=-113%>100% |
| PDD | Consumer Cyclical | 65 | iv/px=0.07<0.1 |
| MMM | Industrials | 64 | iv/px=0.02<0.1 |
| FLO | Consumer Defensive | 64 | div_yield=24.9%>15% |
| FDX | Industrials | 64 | iv/px=0.00<0.1 |
| DELL | Technology | 64 | |roe|=-240%>100% |
| LLY | Healthcare | 64 | iv/px=0.05<0.1 |
| FSLR | Technology | 64 | iv/px=0.03<0.1 |
| VRSK | Industrials | 64 | |roe|=294%>100% |
| WHR | Consumer Cyclical | 63 | div_yield=25.8%>15% |
| AVGO | Technology | 63 | iv/px=0.09<0.1 |
| WDC | Technology | 63 | |roe|=106%>100% |
| VC | Consumer Cyclical | 62 | iv/px=0.00<0.1 |
| APP | Communication Services | 62 | |roe|=156%>100% |
| CHE | Healthcare | 62 | iv/px=0.00<0.1 |
| ATI | Industrials | 62 | iv/px=0.06<0.1 |
| LOPE | Consumer Defensive | 61 | iv/px=0.00<0.1 |
| WU | Financial Services | 61 | div_yield=15.3%>15% |
| AIT | Industrials | 61 | iv/px=0.00<0.1 |
| MTSI | Technology | 61 | iv/px=0.09<0.1 |
| HSY | Consumer Defensive | 60 | iv/px=0.10<0.1 |
| HALO | Healthcare | 60 | |roe|=649%>100% |
| RRR | Consumer Cyclical | 60 | |roe|=171%>100% |
| MTD | Healthcare | 59 | |roe|=-3677%>100% |
| AZO | Consumer Cyclical | 59 | |roe|=-103%>100% |
| ABBV | Healthcare | 58 | |roe|=-129%>100% |
| COKE | Consumer Defensive | 58 | iv/px=0.08<0.1 |
| ANET | Technology | 58 | iv/px=0.00<0.1 |
| P | Technology | 58 | iv/px=0.05<0.1 |
| CVLT | Technology | 58 | |roe|=943%>100% |
| ORLY | Consumer Cyclical | 58 | |roe|=-333%>100% |
| POST | Consumer Defensive | 58 | iv/px=0.00<0.1 |
| PLTR | Technology | 57 | iv/px=0.02<0.1 |
| NTNX | Technology | 57 | |roe|=214%>100% |
| LYV | Communication Services | 57 | |roe|=183%>100% |
| MCD | Consumer Cyclical | 56 | |roe|=-478%>100% |
| MDT | Healthcare | 56 | iv/px=0.00<0.1 |
| ONTO | Technology | 56 | iv/px=0.08<0.1 |
| FMC | Basic Materials | 55 | |roe|=-108%>100%; div_yield=62.7%>15% |
| AIR | Industrials | 55 | iv/px=0.09<0.1 |
| CWEN | Utilities | 54 | div_yield=32.4%>15% |
| AAMI | Financial Services | 54 | |roe|=199%>100% |
| MA | Financial Services | 54 | |roe|=193%>100% |
| IT | Technology | 54 | |roe|=228%>100% |
| FDXF | Industrials | 54 | |roe|=-132%>100% |
| BSX | Healthcare | 54 | iv/px=0.01<0.1 |
| PKG | Consumer Cyclical | 54 | iv/px=0.00<0.1 |
| FTNT | Technology | 53 | |roe|=150%>100% |
| AMD | Technology | 53 | iv/px=0.05<0.1 |
| LUMN | Communication Services | 53 | |roe|=156%>100% |
| HCC | Basic Materials | 53 | iv/px=0.03<0.1 |
| TSLA | Consumer Cyclical | 53 | iv/px=0.05<0.1 |
| ROG | Technology | 52 | iv/px=0.05<0.1 |
| SHOP | Technology | 52 | iv/px=0.08<0.1 |
| ARM | Technology | 52 | iv/px=0.06<0.1 |
| KALU | Basic Materials | 51 | iv/px=0.08<0.1 |
| WYNN | Consumer Cyclical | 50 | |roe|=-119%>100% |
| ALGM | Technology | 50 | iv/px=0.06<0.1 |
| CALX | Technology | 50 | iv/px=0.04<0.1 |
| AMRX | Healthcare | 50 | |roe|=-102%>100% |
| MRVL | Technology | 50 | iv/px=0.03<0.1 |
| STEP | Financial Services | 50 | |roe|=180%>100% |
| KRYS | Healthcare | 50 | iv/px=0.09<0.1 |
| DNOW | Industrials | 50 | iv/px=0.00<0.1 |
| RYAN | Financial Services | 49 | iv/px=0.09<0.1 |
| FORM | Technology | 49 | iv/px=0.08<0.1 |
| KNX | Industrials | 49 | iv/px=0.04<0.1 |
| TOST | Technology | 48 | iv/px=0.03<0.1 |
| LSCC | Technology | 48 | iv/px=0.07<0.1 |
| PRVA | Healthcare | 48 | iv/px=0.08<0.1 |
| HAE | Healthcare | 47 | iv/px=0.09<0.1 |
| DASH | Consumer Cyclical | 46 | iv/px=0.03<0.1 |
| TTMI | Technology | 46 | iv/px=0.06<0.1 |
| RGEN | Healthcare | 46 | iv/px=0.03<0.1 |
| SUPN | Healthcare | 46 | |roe|=-214%>100% |
| EQH | Financial Services | 46 | iv/px=0.00<0.1 |
| SCHW | Financial Services | 46 | iv/px=0.00<0.1 |
| VIRT | Financial Services | 46 | iv/px=0.00<0.1 |
| RSI | Consumer Cyclical | 45 | iv/px=0.03<0.1 |
| FFBC | Financial Services | 45 | iv/px=0.00<0.1 |
| VSEC | Industrials | 45 | iv/px=0.08<0.1 |
| WK | Technology | 44 | |roe|=481%>100% |
| COHR | Technology | 44 | iv/px=0.06<0.1 |
| PTCT | Healthcare | 44 | |roe|=-333%>100% |
| CACC | Financial Services | 44 | iv/px=0.00<0.1 |
| MSGK | Communication Services | 44 | iv/px=0.03<0.1 |
| PANW | Technology | 44 | iv/px=0.06<0.1 |
| KRMN | Industrials | 43 | iv/px=0.03<0.1 |
| VCYT | Healthcare | 43 | iv/px=0.03<0.1 |
| IBKR | Financial Services | 43 | iv/px=0.02<0.1 |
| SWX | Utilities | 43 | iv/px=0.00<0.1 |
| DOCN | Technology | 42 | |roe|=-904%>100% |
| ALAB | Technology | 42 | iv/px=0.02<0.1 |
| DD | Basic Materials | 41 | iv/px=0.09<0.1 |
| CWST | Industrials | 41 | iv/px=0.04<0.1 |
| TKO | Communication Services | 41 | iv/px=0.08<0.1 |
| WAY | Healthcare | 41 | iv/px=0.04<0.1 |
| CAVA | Consumer Cyclical | 40 | iv/px=0.03<0.1 |
| FTRE | Healthcare | 40 | |roe|=-176%>100% |
| CLF | Basic Materials | 40 | iv/px=0.01<0.1 |
| DDOG | Technology | 40 | iv/px=0.03<0.1 |
| SEZL | Financial Services | 39 | iv/px=0.00<0.1 |
| VCEL | Healthcare | 39 | iv/px=0.04<0.1 |
| COHU | Technology | 39 | iv/px=0.07<0.1 |
| ALNY | Healthcare | 38 | iv/px=0.10<0.1 |
| LITE | Technology | 38 | iv/px=0.01<0.1; |roe|=-149%>100% |
| AXON | Industrials | 34 | iv/px=0.08<0.1 |
| CC | Basic Materials | 34 | |roe|=-154%>100% |
| ALGT | Industrials | 32 | iv/px=0.02<0.1 |
| ED | Utilities | 32 | iv/px=0.00<0.1 |
| CLSK | Financial Services | 32 | |roe|=-126%>100% |
| KTOS | Industrials | 32 | iv/px=0.03<0.1 |
| SMTC | Technology | 31 | iv/px=0.05<0.1 |
| BTSG | Healthcare | 31 | iv/px=0.02<0.1 |
| PCG | Utilities | 30 | iv/px=0.00<0.1 |
| CYTK | Healthcare | 28 | |roe|=119%>100% |
| FUN | Consumer Cyclical | 27 | iv/px=0.03<0.1; |roe|=-282%>100% |
| PTGX | Healthcare | 27 | iv/px=0.04<0.1 |
| SPCX | Industrials | 27 | iv/px=0.01<0.1 |
| ALHC | Healthcare | 26 | iv/px=0.04<0.1 |
| SITM | Technology | 26 | iv/px=0.03<0.1 |
| TNDM | Healthcare | 26 | |roe|=-132%>100% |
| PI | Technology | 24 | iv/px=0.08<0.1 |
| TTWO | Communication Services | 21 | iv/px=0.01<0.1 |
| ARWR | Healthcare | 21 | |roe|=-1439%>100% |
| LQDA | Healthcare | 20 | |roe|=-154%>100% |

## Excluded (REITs — FFO variant pending)

ADC, AGNC, AHR, AMH, AMT, APLE, ARE, ARR, BNL, BRX, BXMT, BXP, CBRE, CCI, CDP, CPT, CSGP, CTRE, CUBE, CURB, CUZ, CWK, DLR, DOC, DRH, EGP, ELS, EPR, EPRT, EQIX, ESS, EXR, FR, FRT, GLPI, HIW, HR, HST, INVH, IRM, IRT, JLL, KIM, KRC, KRG, LAMR, LTC, MAA, MAC, MPT, MRP, NLY, NNN, NTST, O, OHI, OUT, PEB, PECO, PK, PLD, PSA, REG, REXR, RHP, RITM, RYN, SBAC, SBRA, SHO, SKT, SLG, SPG, STAG, STWD, SUI, TRNO, UDR, VICI, VMRK, VNO, VTR, WELL, WPC, WY

## Errors

| Sym | Error |
|---|---|
| ITGR | edgar: ITGR: ticker absent from company_tickers.json |
| OZK | edgar: HTTP Error 404: Not Found |
