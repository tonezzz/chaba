# VI scorer v2 — proposal for the NEXT paper-track iteration (2026-12-13)

Card: `vi-score-v2-cyclical-penalty-moat-pillar-b1266f` (ref DEV-2296).
Status: **implemented as a parallel opt-in variant; NOT adopted.** The
OPS-2286 paper track runs scorer v1 untouched — `vi-score.py` defaults
to `--scorer v1` and every v1 code path is byte-identical. Adoption is
gated on the card's own deferral rule (>=2 quarterly refreshes of live
data) plus Tony's sign-off.

## Defects addressed

1. **Cycle leak** (lesson-60d310cb399c, RCL.BK): snapshot metrics flatter
   cyclicals at good cycle points. RCL.BK passed gate+trigger with 16x
   earnings swings.
2. **Moat pillar flat**: v1 `moat_proxies` = 0.33 for essentially every
   name — confirmed live in this session's smoke run (16/16 names at
   0.33). Root cause found while implementing: `incomeStatementHistory`
   is gutted upstream AND `annualTotalRevenue`/`annualOperatingRevenue`
   were never in vi-score's `TS_TYPES`, so `revenue=None` →
   `capex_rev`/`rd_rev`/`has_rd` all fell to neutral defaults, and both
   margin CVs were `None` → `stab_s=0.3`.
3. **Mid-cycle normalization**: commodity cyclicals valued on spot/3y-avg
   NI.

## What v2 changes (scripts/vi-score.py `--scorer v2`)

- **Consistency (w15):** new `ni_swing` metric = max/min of positive-NI
  years (>=3 required). Component multiplied by `min(1, 3/swing)`; names
  with swing >3x hard-capped at 0.5. RCL.BK swing = 16.4x → consistency
  ~0.19x base.
- **Moat (w15):** real proxies instead of the flat formula — mean margin
  stability from TWO CVs (`op_margin_cv_ts`, `gp_margin_cv_ts` computed
  from the timeseries endpoint, falling back to the gutted quoteSummary
  fields), continuous `rd_rev` intensity (sat at 15%), and `capex_rev`
  asset-light term (unchanged shape). Intangibles/`nppe_assets` metrics
  are now collected for the dossier but deliberately NOT scored: the
  backtest showed both anti-predict 12m returns (ρ = −0.113 / −0.099).
- **Valuation/MOS (w20):** names with `ni_swing > 2` are valued on
  `ni_norm = min(3y-avg NI, positive-year median NI)` for both
  `earnings_yield` and `iv_earn`. Non-cyclicals unchanged.
- Revenue resolution: v2 reads `annualOperatingRevenue` from the
  timeseries endpoint (PIT-verified in the Phase-2 backtest). **v1
  deliberately does not** — its `revenue` stays `None`, preserving the
  live scores exactly.

## Backtest sensitivity (scripts/vi-backtest.py `--scorer v2`)

Same PIT walk-forward, same universe/dates/weights; v2 adds `ni_swing`
to the consistency component (direction −1) and mid-cycle
`earnings_yield` for swing>2 names. Full rerun: 168/169 names fetched,
2951 scored obs — `docs/reports/vi-backtest-v2-2026-12-13.{json,md}`.

| Region | Horizon | v1 ρ/date | v2 ρ/date | v1 Q5−Q1 | v2 Q5−Q1 | v1 hit | v2 hit |
|---|---|---|---|---|---|---|---|
| TH | 3m | +0.141 | +0.142 | +1.7pp | +2.1pp | 55% | 56% |
| TH | 6m | +0.165 | +0.163 | +4.9pp | **+6.2pp** | 54% | 56% |
| TH | 12m | +0.183 | **+0.188** | +8.6pp | +8.6pp | 57% | 57% |
| US | 12m | +0.041 | +0.038 | +5.0pp | +3.9pp | 47% | 47% |

TH 12m per-date Spearman: 13/14 positive under v2 (same single negative
date as v1, 2025-06-30). 638/2951 obs (~22%) got mid-cycle earnings.

**Verdict: the penalized score KEEPS the TH top-quintile edge** — slightly
better on every TH horizon except a wash at 12m spread. The cyclical
penalty does not destroy the signal; if anything the 6m spread improved.

## Recommendation

- Adopt scorer v2 for the **next** paper-track iteration (parallel
  track): run `vi-score.py --scorer v2` at the next quarterly refresh
  alongside v1 for one cycle, compare gated sets, then decide.
- Do NOT retrofit v2 into the current OPS-2286 track — the deferral
  rule exists precisely because mid-experiment scorer changes
  contaminate the record.
- US sleeve remains excluded (no edge under either scorer).

## Reproduce

```
python3 scripts/vi-score.py --scorer v2 --thai 80 --us 89 \
    --json reports/vi-score-v2-<date>.json --md reports/vi-score-v2-<date>.md
python3 scripts/vi-backtest.py --scorer v2 --out-prefix vi-backtest-v2
```
