# VI-Quant Hybrid — Phase 0 scorecard (2026-12-19)

Universe: 80 liquid SET names (siamchart turnover rank) + 0 US large caps. Scored 0; **0 pass the gate** (score≥60 AND price ≤ 77% of intrinsic value).

Data: Yahoo quoteSummary + fundamentals-timeseries (crumb auth) for annual fundamentals; Yahoo chart API for prices/trend. Thai cash-flow statement module is gutted upstream — FCF comes from the timeseries endpoint. See docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.

## Gated candidates (score + MOS)

| Sym | Region | Score | Price | IV | P/IV | FCF yld | ROE | NetD/EBITDA | Int cov | >200d | VI+/VI- | ADX |
|---|---|---|---|---|---|---|---|---|---|---|---|---|

## Top 25 by score (regardless of gate)

| Sym | Region | Score | Gate | Price | IV | P/IV | Components |
|---|---|---|---|---|---|---|---|

## Dossiers — gated names

## Known data gaps (Phase 0)

- Yahoo `cashflowStatementHistory` module is gutted (netIncome only); FCF/OCF/debt series come from `fundamentals-timeseries` which itself lacks EBITDA, dividends-paid, and ROE fields — EBITDA≈EBIT+D&A, ROE computed, dividends proxied by yield.
- Insider ownership exists for .BK (`heldPercentInsiders`) but US coverage is spotty; auditor churn has no free source.
- Thai universe = top-80 by median daily turnover (siamchart EOD zip), not official SET50/SET100 constituent lists.
- Intrinsic value is a crude FCF-yield heuristic (9% TH / 7% US required yield) — a screening device, not a DCF.
- Fundamentals are current-snapshot only; Layer-4 honest backtest needs point-in-time archives (Phase 1+).
