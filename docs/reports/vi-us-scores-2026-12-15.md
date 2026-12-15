# VI-US scores — 2026-12-15

Advisory VI-US extension scorecard (card vi-us-build-edgar-adapter-universe-secto-3c0d75). Fundamentals: SEC EDGAR companyfacts; prices: Yahoo chart; sector/shares/insider fill: Yahoo quoteSummary. Scored through the **unmodified** `vi-score.py` score()/intrinsic_value() — master scorer is canonical (run-2 used a dispatch-variant scorer; comparisons are directional only). **No gate/selection changes; no US names in the paper book.**

Scored 2 names (explicit list); 0 excluded (REITs), 0 errors; **0 pass the gate** (score≥60 AND px ≤ 0.77×IV, degenerate-flagged names ineligible); 2 degenerate.

## Sector overrides applied (v1)

- **Financials**: balance_sheet + moat_proxies neutralized to 0.5; IV = earnings leg only (bank net-debt/FCF legs are mis-specified).
- **REITs**: excluded — FFO basis not modeled in v1.
- **Utilities**: scored as-is, flagged degraded FCF leg (regulated capex under-tagged in EDGAR).

## Gate-passing names

| Sym | Sector | Score | Px | IV | P/IV | ROE | Div yld | NetD/EBITDA | Shares src |
|---|---|---|---|---|---|---|---|---|---|

## Top 25 by score

| Sym | Sector | Score | Gate | Px | IV | P/IV | ROE | ND/EBITDA |
|---|---|---|---|---|---|---|---|---|
| FOX | Communication Services | 84 | — | 62.34 | 61633299400.52 | 0.00 | 14.5% | 1.4 |
| FOXA | Communication Services | 80 | — | 69.59 | 61633299400.52 | 0.00 | 14.5% | 1.4 |

## Degenerate-score flags (OPS-2440)

Pre-registered sanity thresholds: iv/px >5x or <0.1x, |ROE|>100%, div_yield>15%. Flagged names are marked, not silently scored; `gate_eligible` is False for them.

| Sym | Sector | Score | Reasons |
|---|---|---|---|
| FOX | Communication Services | 84 | iv/px=988663767.2>5; div_yield=1093535791.0%>15% |
| FOXA | Communication Services | 80 | iv/px=885663208.0>5; div_yield=979609498.0%>15% |
