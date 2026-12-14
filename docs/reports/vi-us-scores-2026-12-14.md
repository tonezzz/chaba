# VI-US scores — 2026-12-14

Advisory VI-US extension scorecard (card vi-us-build-edgar-adapter-universe-secto-3c0d75). Fundamentals: SEC EDGAR companyfacts; prices: Yahoo chart; sector/shares/insider fill: Yahoo quoteSummary. Scored through the **unmodified** `vi-score.py` score()/intrinsic_value() — master scorer is canonical (run-2 used a dispatch-variant scorer; comparisons are directional only). **No gate/selection changes; no US names in the paper book.**

Scored 85 names (run-2 85-name overlap (validation set)); 0 excluded (REITs), 0 errors; **3 pass the gate** (score≥60 AND px ≤ 0.77×IV).

## Sector overrides applied (v1)

- **Financials**: balance_sheet + moat_proxies neutralized to 0.5; IV = earnings leg only (bank net-debt/FCF legs are mis-specified).
- **REITs**: excluded — FFO basis not modeled in v1.
- **Utilities**: scored as-is, flagged degraded FCF leg (regulated capex under-tagged in EDGAR).

## Gate-passing names

| Sym | Sector | Score | Px | IV | P/IV | ROE | Div yld | NetD/EBITDA | Shares src |
|---|---|---|---|---|---|---|---|---|---|
| CMCSA | Communication Services | 82 | 26.38 | 66.22 | 0.40 | 20.6% | 5.0% | -0.1 | xbrl_wavg |
| BKNG | Consumer Cyclical | 70 | 155.47 | 2272.33 | 0.07 | -96.9% | 24.6% | 0.4 | xbrl_wavg |
| T | Communication Services | 66 | 22.53 | 31.38 | 0.72 | 17.4% | 5.1% | 2.8 | xbrl_wavg |

## Top 25 by score

| Sym | Sector | Score | Gate | Px | IV | P/IV | ROE | ND/EBITDA |
|---|---|---|---|---|---|---|---|---|
| CMCSA | Communication Services | 82 | PASS | 26.38 | 66.22 | 0.40 | 20.6% | -0.1 |
| QCOM | Technology | 80 | — | 155.65 | 130.08 | 1.20 | 44.8% | 1.0 |
| INTU | Technology | 80 | — | 277.49 | 195.94 | 1.42 | 24.0% | 0.7 |
| NKE | Consumer Cyclical | 78 | — | 34.16 | 38.67 | 0.88 | 20.9% | 0.5 |
| ACN | Technology | 77 | — | 238.93 | 179.76 | 1.33 | 26.5% | -1.0 |
| ADBE | Technology | 74 | — | 207.89 | 202.05 | 1.03 | 61.3% | 0.1 |
| CRM | Technology | 73 | — | 164.55 | 88.61 | 1.86 | 12.6% | 1.2 |
| MRK | Healthcare | 72 | — | 139.17 | 67.88 | 2.05 | 34.7% | 1.4 |
| ADP | Technology | 72 | — | 311.30 | 144.58 | 2.15 | 73.2% | 0.3 |
| PG | Consumer Defensive | 72 | — | 173.06 | 89.86 | 1.93 | 29.5% | 1.1 |
| WMT | Consumer Defensive | 71 | — | 124.17 | 25.35 | 4.90 | 22.0% | 0.9 |
| AAPL | Technology | 70 | — | 338.65 | 109.31 | 3.10 | 117.9% | 0.4 |
| NVDA | Technology | 70 | — | 127.53 | 35.85 | 3.56 | 76.3% | -0.0 |
| CAT | Industrials | 70 | — | 530.00 | 302.58 | 1.75 | 41.7% | 2.0 |
| CSCO | Technology | 70 | — | 117.58 | 40.33 | 2.92 | 26.4% | 1.2 |
| GILD | Healthcare | 70 | — | 166.23 | 55.61 | 2.99 | 37.5% | 2.2 |
| LRCX | Technology | 70 | — | 182.15 | 54.98 | 3.31 | 58.3% | -0.2 |
| BKNG | Consumer Cyclical | 70 | PASS | 155.47 | 2272.33 | 0.07 | -96.9% | 0.4 |
| AMAT | Technology | 70 | — | 309.87 | 115.51 | 2.68 | 38.6% | 0.0 |
| KLAC | Technology | 70 | — | 142.10 | 38.05 | 3.73 | 76.1% | 0.7 |
| JNJ | Healthcare | 69 | — | 258.48 | 113.27 | 2.28 | 32.9% | 0.8 |
| VZ | Communication Services | 69 | — | 47.93 | 33.07 | 1.45 | 16.7% | 2.0 |
| HD | Consumer Cyclical | 68 | — | 346.02 | 211.10 | 1.64 | 110.5% | 2.0 |
| COST | Consumer Defensive | 67 | — | 1048.88 | 255.52 | 4.10 | 25.8% | -1.0 |
| ABT | Healthcare | 66 | — | 104.10 | 51.23 | 2.03 | 12.5% | 0.9 |
