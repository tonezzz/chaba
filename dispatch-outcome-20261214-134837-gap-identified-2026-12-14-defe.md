# Dispatch outcome — vi-mid-cap-universe-expansion-score-flag-080f5f

## What was done

Phase 1 (audit) + Phase 2 (eval) completed end-to-end on idc02.

**Data-source audit.** The whole VI stack reads free Yahoo endpoints —
no SET factsheet/MDDB/yfinance path is used: fundamentals =
`/ws/fundamentals-timeseries` annual (~5 FY) + quarterly (~7Q) types;
live scorecard adds quoteSummary (crumb auth); prices/dividends = v8
chart API; universe rank = siamchart `set-archive_EOD.zip` median
daily turnover. `vi-flags.py` reads the SAME timeseries endpoint, so
flag coverage == fundamentals coverage; the TOA.BK/SYNTEC.BK
"flags-not-computed" gap was universe scope (`--thai 80`), not data.

**Coverage (ranks 81-150 by turnover).** 70/70 names return annual
timeseries; 65 have ≥5/10 key fields at ≥3FY; 67/70 scored in the
backtest (CIMBT no bars; GLD/TFFIF are fund/ETF). PIT tail beyond
rank-288 turnover: 77/167 deep coverage (incl. delisted), 90 none —
Yahoo coverage effectively ends ~rank 227-288.

**Eval.** New `--no-us` flag on `vi-backtest.py`; ran `--thai 150`
→ 2548 obs / 145 TH syms. Split obs by liquidity rank and ran
`vi-paper-replay.py` per tier (owner snapshot regenerated for top-150):

| universe | ret | bench | excess |
|---|---|---|---|
| core80 | +46.1% | +26.4% | **+19.7pp** (reproduces committed baseline exactly) |
| all150 | +6.7% | +17.1% | **−10.3pp** |
| mid70 only | −11.4% | +6.3% | **−17.6pp** |

Quintile spread (rank-score): core80 +1.8/+6.1/+8.9% (3/6/12m) vs
mid70 **−1.9/−2.7/−4.5%**. Gate pass rate: mid 9.1% > core 8.8% —
mid-caps pass MORE because the absolute Phase-0 score is miscalibrated
across size tiers (mean 58.5 vs 54.7). Selected mid names averaged
−0.09%/qtr vs +3.61% for core picks.

## Result

**The VI edge does NOT extend into ranks 81-150; coverage costs ~$0
(the free Yahoo path already serves it) — the signal itself fails.**
Recommendation: keep scorecard/gate universe ~top-80-100. Flag layer
may extend to mid-caps today for free (`vi-flags.py --thai 150`).
Follow-up card filed: OPS-2411 (score recalibration across size
tiers — prerequisite IF mid-cap expansion is ever revisited).

## Deliverables (committed f2e8d14370c on dispatch branch)

- `docs/reports/vi-midcap-universe-2026-12-14.{md,json}` — report +
  machine-readable coverage table, tier stats, replay numbers
- `docs/reports/vi-backtest-midcap150-2026-12-14.{md,json}` — expanded
  backtest (obs for 145 TH syms)
- `docs/reports/vi-replay-midcap-{core80,all150,mid70}-2026-12-14.{md,json}`
- `docs/reports/vi-flags-midcap-smoke-2026-12-14.{md,json}` — flag
  coverage proof on 6 mid-cap names
- `scripts/vi-backtest.py` — new `--no-us` flag (TH-only runs)
- `docs/ssot/jobs/analysis/2026-12-14-vi-midcap-universe.yml` — job trail

## How to verify

`python3 scripts/vi-backtest.py --thai 150 --no-us --no-layer2
--out-prefix /tmp/check` reproduces fetch+score (caches make reruns
fast); split obs by `liq_rank<=80` vs `81-150` and run
`vi-paper-replay.py --backtest <subset>` — core80 must print
+46.1% vs +26.4% bench.

## Lessons

- `docs/reports/vi-backtest-*.json` obs carry everything needed for
  tier-split analysis EXCEPT liquidity rank — re-derive rank from
  `viscore.thai_universe(N)` ordering (deterministic per EOD zip).
- `vi-paper-replay.py` benchmark is recomputed per obs subset —
  subset JSONs give correct per-tier benches for free.
- Absolute Phase-0 score is NOT size-neutral: smaller asset bases
  saturate profitability/balance-sheet components → higher scores,
  more gate-passers, worse picks. Rank-score backtest and absolute
  gate can disagree; check both before universe changes.
- YAML job files: a `: ` inside a plain list item breaks the SSOT
  validator — use `—` or quote.
