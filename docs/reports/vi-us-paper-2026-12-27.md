# VI-US paper shadow — 2026-12-27

Mark-only US shadow book (card vi-us-shadow-book-start-accumulating-us-7dcd7a / OPS-2440, Tony directive 2026-12-14 option 4). Scores via `vi-us-score.py` (EDGAR + sector overrides) over the 85-name OPS-2425 overlap; selection = TH gate semantics (score≥60 AND px≤0.77×IV) with degenerate-flagged names ineligible, top-quintile fallback when <5 gated. **Advisory only — no promotion path, no TH book contamination.**

- pit_mode: **full_pit**
- rule fired: **top-quintile** (gate produced 2 eligible name(s) (<5) -> widened to top quintile: top 14 of 68 non-degenerate scored US names by score)
- book NAV: $104,121.22 (cum 4.1%)
- period return: 1.9% | bench: 1.7% (cum 4.7%)
- universe: 85 scored, 2 gate-eligible, 17 degenerate, 0 excluded, 0 errors

## Selected book (equal weight, mark-only)

| Sym | Sector | Score | Px | IV | P/IV |
|---|---|---|---|---|---|
| CMCSA | Communication Services | 82 | 26.62 | 66.22 | 0.40 |
| INTU | Technology | 80 | 277.76 | 195.94 | 1.42 |
| QCOM | Technology | 79 | 168.85 | 130.08 | 1.30 |
| NKE | Consumer Cyclical | 78 | 31.75 | 38.67 | 0.82 |
| ACN | Technology | 78 | 222.15 | 183.34 | 1.21 |
| ADBE | Technology | 74 | 205.09 | 202.05 | 1.02 |
| CRM | Technology | 74 | 157.66 | 88.61 | 1.78 |
| MRK | Healthcare | 73 | 136.02 | 67.88 | 2.00 |
| ADP | Technology | 72 | 311.02 | 144.58 | 2.15 |
| PG | Consumer Defensive | 72 | 174.28 | 89.86 | 1.94 |
| WMT | Consumer Defensive | 71 | 121.78 | 25.35 | 4.80 |
| GILD | Healthcare | 71 | 156.56 | 55.61 | 2.82 |
| NVDA | Technology | 70 | 141.22 | 35.85 | 3.94 |
| CAT | Industrials | 70 | 571.11 | 302.58 | 1.89 |

## Degenerate flags this refresh

| Sym | Reasons |
|---|---|
| AAPL | |roe|=118%>100% |
| ABBV | |roe|=-129%>100% |
| AMD | iv/px=0.04<0.1 |
| AVGO | iv/px=0.08<0.1 |
| BKNG | iv/px=14.8>5; div_yield=25.0%>15% |
| HD | |roe|=111%>100% |
| LLY | iv/px=0.05<0.1 |
| MA | |roe|=193%>100% |
| MCD | |roe|=-478%>100% |
| MDT | iv/px=0.00<0.1 |
| ORLY | |roe|=-333%>100% |
| PANW | iv/px=0.05<0.1 |
| PLTR | iv/px=0.02<0.1 |
| PM | |roe|=-114%>100% |
| SHOP | iv/px=0.07<0.1 |
| TSLA | iv/px=0.05<0.1 |
| TXN | iv/px=0.09<0.1 |

## Recent periods

| Date | Rule | Nav | Period | Cum | Bench cum |
|---|---|---|---|---|---|
| 2026-12-14 | top-quintile | $100,000 | — | 0.0% | 0.0% |
| 2026-12-20 | top-quintile | $102,192 | 2.2% | 2.2% | 2.9% |
| 2026-12-27 | top-quintile | $104,121 | 1.9% | 4.1% | 4.7% |
