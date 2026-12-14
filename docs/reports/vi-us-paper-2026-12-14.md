# VI-US paper shadow — 2026-12-14

Mark-only US shadow book (card vi-us-shadow-book-start-accumulating-us-7dcd7a / OPS-2440, Tony directive 2026-12-14 option 4). Scores via `vi-us-score.py` (EDGAR + sector overrides) over the 85-name OPS-2425 overlap; selection = TH gate semantics (score≥60 AND px≤0.77×IV) with degenerate-flagged names ineligible, top-quintile fallback when <5 gated. **Advisory only — no promotion path, no TH book contamination.**

- rule fired: **top-quintile** (gate produced 2 eligible name(s) (<5) -> widened to top quintile: top 14 of 69 non-degenerate scored US names by score)
- book NAV: $100,000.00 (cum 0.0%)
- period return: — | bench: — (cum 0.0%)
- universe: 85 scored, 2 gate-eligible, 16 degenerate, 0 excluded, 0 errors

## Selected book (equal weight, mark-only)

| Sym | Sector | Score | Px | IV | P/IV |
|---|---|---|---|---|---|
| CMCSA | Communication Services | 82 | 26.38 | 66.22 | 0.40 |
| QCOM | Technology | 80 | 155.65 | 130.08 | 1.20 |
| INTU | Technology | 80 | 277.49 | 195.94 | 1.42 |
| NKE | Consumer Cyclical | 78 | 34.16 | 38.67 | 0.88 |
| ACN | Technology | 77 | 238.93 | 179.76 | 1.33 |
| ADBE | Technology | 74 | 207.89 | 202.05 | 1.03 |
| CRM | Technology | 73 | 164.55 | 88.61 | 1.86 |
| MRK | Healthcare | 72 | 139.17 | 67.88 | 2.05 |
| ADP | Technology | 72 | 311.30 | 144.58 | 2.15 |
| PG | Consumer Defensive | 72 | 173.06 | 89.86 | 1.93 |
| WMT | Consumer Defensive | 71 | 124.17 | 25.35 | 4.90 |
| NVDA | Technology | 70 | 127.53 | 35.85 | 3.56 |
| CAT | Industrials | 70 | 530.00 | 302.58 | 1.75 |
| CSCO | Technology | 70 | 117.58 | 40.33 | 2.92 |

## Degenerate flags this refresh

| Sym | Reasons |
|---|---|
| AAPL | |roe|=118%>100% |
| ABBV | |roe|=-129%>100% |
| AMD | iv/px=0.05<0.1 |
| AVGO | iv/px=0.09<0.1 |
| BKNG | iv/px=14.6>5; div_yield=24.6%>15% |
| HD | |roe|=111%>100% |
| LLY | iv/px=0.05<0.1 |
| MA | |roe|=193%>100% |
| MCD | |roe|=-478%>100% |
| MDT | iv/px=0.00<0.1 |
| ORLY | |roe|=-333%>100% |
| PANW | iv/px=0.06<0.1 |
| PLTR | iv/px=0.02<0.1 |
| PM | |roe|=-114%>100% |
| SHOP | iv/px=0.08<0.1 |
| TSLA | iv/px=0.05<0.1 |

## Recent periods

| Date | Rule | Nav | Period | Cum | Bench cum |
|---|---|---|---|---|---|
| 2026-12-14 | top-quintile | $100,000 | — | 0.0% | 0.0% |
