# Dispatch outcome — trading-session-intraday-god-baseline

Card: `trading-session-intraday-god-baseline` (program
trading-strategy-evaluation-program). Built the first Session/Intraday
God baseline on the expanded SET intraday archive.

## What changed

- `experiments/trading-strategy-eval/session_intraday_baseline.py` (new)
  — reproducible research script. Builds a per-symbol-day feature panel
  from `data/set_intraday/*_1h.csv` under the explicit SET session
  calendar (ICT; verified vs set.or.th: trading I 10:00–12:30, trading
  II ~14:30–16:30, auctions), tests all 7 card hypotheses with
  split-half IS/OOS, day-level t-stats, liquidity terciles, global
  overnight conditioning, and a 6-leg hindsight Oracle vs executable
  rules at the registry 0.15%/side cost.
- `docs/reports/trading-strategy-eval/session-intraday-baseline.md` +
  `.json` + `session-intraday-day-panel.csv` (49,890 symbol-days,
  106 symbols, 2024-12-16→2026-12-14) — verdicts and evidence.
- `docs/ssot/jobs/experiments/2026-12-14-session-intraday-god-baseline.yml`
  — job evidence trail.
- `experiments/trading-strategy-eval/README.md` — pointer + run docs.

## Result

Verdicts: Q1 morning→afternoon REJECT; Q2 "buy morning weakness on
strong-breadth days" REJECTED-inverted (strength wins); Q3 jump
continuation is real (+26bp/day gross, t=5.3) but sub-cost — reject as
retail trade; Q4 close→next REJECT; Q5 liquidity tiers change costs not
verdicts; Q6 global overnight orders the gap only, no intraday edge —
reject as signal; Q7 Oracle +140bp/day vs best rule −2.7bp/day — no
simple capture.

One INCUBATE candidate named for forward paper testing:
**breadth-conditioned afternoon momentum tilt** (≥60–65% morning
breadth → buy top-tercile morning winners ~14:30, exit close; ~+12bp
net of 30bp RT on 31–74 event days). One watch-list item (jump
continuation) gated on ≤~20bp RT execution.

## Verification

- Script reruns deterministically: panel-csv reuse path verified
  (~30s); fresh build ~4.5min. `node scripts/ssot-validate-all.mjs`:
  0 errors.
- Inputs are gitignored runtime data copied read-only from tony-dell;
  global series fetched via `live/fetch_global_indexes_wave2.py --only`.
- No wave-1 registry rules touched; no alerts implemented (per scope).

## Notes for merge-sweep

- `experiments/gold-thb-usd-causality/data/usd_thb.csv` shows modified
  in the worktree — pre-existing runtime drift from the data sync, NOT
  part of this change; left unstaged.
- The 6MB day-panel CSV is committed deliberately: it freezes the exact
  evaluation window (future collector appends would otherwise change
  rerun results).

lessons:
  - Pandas .isin() is exact-match — "^"-prefixed index symbols need
    str.startswith filtering or they silently enter stock universes.
  - Cross-sectional intraday stats must collapse to per-day means
    before t-tests; pooled symbol-day t overstates by ~sqrt(N/day).
  - Yahoo 1h bars around the SET lunch are misleading — the 14:00 ICT
    bar open is a pre-14:30 print; verify window proxies on finer bars.
  - scipy isn't guaranteed on dispatch hosts — rank-based Spearman
    avoids the dependency.
  - Write tool created a stray sibling worktree dir on a path typo —
    double-check absolute paths before write on dispatch worktrees.
