# VI-US degenerate-score flags — 2026-12-14

The flag pass over the 85-name OPS-2425 scored set (card vi-us-shadow-book-start-accumulating-us-7dcd7a / OPS-2440). Rules live in `vi-us-score.py degenerate_reasons()` — pre-registered sanity thresholds: **iv/px >5x or <0.1x, |ROE|>100%, dividend_yield>15%**. Flagged names are marked `degenerate`, get `gate_eligible=false`, and are excluded from the US shadow book selection. Scores themselves are unchanged — flags warn, they do not rewrite the scorer.

## Flagged names (16 of 85 scored)

| Sym | Sector | Score | Raw gate | Flags |
|---|---|---|---|---|
| AAPL | Technology | 70 | — | |roe|=118%>100% |
| BKNG | Consumer Cyclical | 70 | — | iv/px=14.6>5; div_yield=24.6%>15% |
| HD | Consumer Cyclical | 68 | — | |roe|=111%>100% |
| PM | Consumer Defensive | 66 | — | |roe|=-114%>100% |
| LLY | Healthcare | 64 | — | iv/px=0.05<0.1 |
| AVGO | Technology | 63 | — | iv/px=0.09<0.1 |
| ABBV | Healthcare | 58 | — | |roe|=-129%>100% |
| ORLY | Consumer Cyclical | 58 | — | |roe|=-333%>100% |
| PLTR | Technology | 57 | — | iv/px=0.02<0.1 |
| MCD | Consumer Cyclical | 57 | — | |roe|=-478%>100% |
| MDT | Healthcare | 57 | — | iv/px=0.00<0.1 |
| MA | Financial Services | 54 | — | |roe|=193%>100% |
| AMD | Technology | 53 | — | iv/px=0.05<0.1 |
| TSLA | Consumer Cyclical | 53 | — | iv/px=0.05<0.1 |
| SHOP | Technology | 52 | — | iv/px=0.08<0.1 |
| PANW | Technology | 44 | — | iv/px=0.06<0.1 |

## Reading

- **BKNG** is the case that motivated the flags: iv/px=14.6 and div_yield=24.6% — buyback/one-time items break the earnings leg, IV 2272 vs px 155 is nonsense. It was the only raw gate-passer flagged; after flags, gate-eligible = **CMCSA, T** (2 < MIN_GATE 5, so the shadow book fired its top-quintile fallback).
- **iv/px<0.1** (9 names: AMD AVGO LLY MDT PANW PLTR SHOP TSLA + BKNG inverse) — IV collapses to ~0, usually negative/near-zero normalized earnings; the valuation leg is meaningless.
- **|ROE|>100%** (7 names: AAPL HD MA MCD ORLY PM ABBV) — mostly legitimate buyback-heavy compounders where equity is thin vs earnings; flagged conservatively per spec. Several are high-scorers (AAPL 70, HD 68) — the flag says "score inputs suspect", not "bad company"; revisit thresholds if it proves over-broad.
- iv/px>5x only fired on BKNG; div_yield>15% only on BKNG.

## Reproduce

`python3 scripts/vi-us-score.py --overlap` emits the same flags in the score JSON (`degenerate`, `gate_eligible`) and a 'Degenerate-score flags' MD section; `vi-us-paper.py refresh` carries them into docs/reports/vi-us-paper-<date>.{json,md}.
