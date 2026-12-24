# Dispatch outcome — vi-quant-hybrid-stock-framework-phase-0-77135e

## What was delivered

Phase 0/1 of the VI-quant hybrid stock framework, committed on the
dispatch branch (not pushed, per dispatch rules):

- `scripts/vi-score.py` — stdlib-only scorer. Layer-1 VI business score
  (profitability 20 / earnings consistency 15 / balance sheet 20 /
  moat proxies 15 / owner alignment 10 / valuation-MOS 20), gate =
  score>=60 AND price <= 0.77 × intrinsic value (IV = avg-3y
  FCF/share ÷ required yield, 9% TH / 7% US; earnings-based IV
  cross-check). Also computes Layer-2 support metrics per name
  (200d/200w SMA position, Vortex VI+/VI-, ADX-14) from chunked Yahoo
  daily bars reusing `candle-backtest.fetch_bars`.
- `docs/reports/2026-12-12-vi-score-phase0.md` + `.json` — the scored
  candidate report (durable copy; `reports/*` is gitignored so the
  script's default output path is not committed).
- `docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml` — decision
  trail with data findings, caveats, verify steps.

## Results

149 names scored (80 liquid SET ranked by median daily turnover from
the siamchart EOD zip + 70 US large caps; THCOM.BK missing from Yahoo
quoteSummary). 6 pass the gate, all Thai: **BBL, TOP, RCL, SPALI,
SIRI, AEONTS**. Top scores regardless of gate: PTTEP 80.4 (P/IV 0.78,
just misses MOS), TFG 77.6, AMATA/BTG/THAI/ADVANC ~74.

## Phase-0 task answers

1. Yahoo quoteSummary fundamentals coverage VERIFIED for .BK and US —
   income/balance history (4y), key statistics, financialData. Crumb
   auth required; `fc.yahoo.com` 404s — bootstrap cookies via
   `guce.yahoo.com/consent` then `/v1/test/getcrumb` (and validate the
   crumb isn't a JSON error).
2. Alternatives eval moot — free Yahoo path is sufficient for V0.
   `cashflowStatementHistory` is gutted upstream (netIncome only, even
   AAPL); FCF/OCF/debt/equity come from
   `/ws/fundamentals-timeseries/.../timeseries` which works for .BK.
   Yield fields are unit-inconsistent (parse `fmt`, not `raw`).
3. `vi-score.py` built; output = markdown + JSON, no DB writes, no
   recurring job.
4. AV premium remains Tony's gate — not needed for Phase 0.

## How to verify

```
python3 scripts/vi-score.py --thai 5 --us 5 --no-bars --json /tmp/x.json --md /tmp/x.md
```

Fundamentals/bars are cached under `data/vi-score/` + `data/candle-backtest/`
(gitignored); `--refresh` forces refetch. Read
docs/reports/2026-12-12-vi-score-phase0.md — gated table, top-25, and
per-name dossiers with trend data.

## Caveats for the reviewer

- IV is a crude FCF-yield heuristic, not a DCF; utilities/REITs look
  systematically expensive (high capex → low FCF).
- Thai fundamentals ~4y deep; moat proxies thin (no sector-relative
  margins, no auditor churn, no dividends-paid series).
- Fundamentals are current-snapshot — Layer-4 honest backtest needs
  point-in-time archives (Phase 1+).

lessons:
- Yahoo quoteSummary auth: fc.yahoo.com 404s now; seed cookies from guce.yahoo.com/consent, and validate getcrumb output isn't a JSON error (bogus crumb = silent 401s on every call).
- Yahoo `cashflowStatementHistory` is gutted upstream (netIncome only) — use /ws/fundamentals-timeseries/v1/finance/timeseries for annual FCF/OCF/debt/equity; it covers .BK too.
- Yahoo yield fields mix units: dividendYield raw=fraction but fiveYearAvgDividendYield raw=percent — parse the fmt string.
- reports/* is gitignored in chaba — durable report artifacts belong in docs/reports/.
- THCOM.BK is absent from Yahoo quoteSummary entirely ("Quote not found") though it still trades on SET.
