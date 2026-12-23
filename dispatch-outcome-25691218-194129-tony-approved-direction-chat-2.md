# Dispatch outcome — lab-set-pead-study (OPS-0137)

**Verdict: NULL for tradeable PEAD on SET** — a real, placebo-clean
announcement-window anomaly exists, but it lives in the announcement
reaction + first days and reverses by week 3–9; a lookahead-free
close-of-t0 entry captures none of it net of 0.70% RT costs.

## What was built

- `experiments/fdi-sector-impact/research/pead_build_events.py` —
  earnings calendar: SET newswire F45 operating-result items →
  (ticker, announce ts, fiscal endDate, quarter, as-reported EPS) joined
  to the set50_factsheets xlsx panel (EPS/NP YoY, SUE). No restated
  figures.
- `experiments/fdi-sector-impact/research/pead_event_study.py` —
  market-model CARs vs SET index (est window −60..−11), 10 windows,
  3 surprise variants (Yahoo estimate surprise primary at 74%
  coverage, eps_yoy, sue), cohort-level terciles, label-permutation +
  shifted-date placebos.
- `experiments/fdi-sector-impact/research/pead_backtest.py` — tradeable
  daily sim: LONG tercile baskets at close of t0, holds 20/60td,
  FRACTION=0.04, 0.35%+0.35% costs, vs SET50/SET BH; placebos =
  per-event ±15–50td date shifts, within-cohort label permutation,
  era-matched random dates (200 boots each).

## Key numbers

- Coverage: 1,003 events / 50 tickers / 19 cohorts (2022Q1–2026Q2);
  Yahoo-surprise scored n=746 (74% ≥ 30% threshold → primary per
  pre-registration). Done-when bars all met.
- Event study (yf_surprise): T3−T1 CAR spread d0 +2.51% (cohort
  t=7.49, perm p<0.001), p5 +3.58% (p<0.001), p20 +2.75% (p=0.0075);
  m5_0 pre-drift +2.93% (p<0.001); p63 −0.35% n.s.
- Tradeable windows: d1_5 +1.07% n.s., d1_20 +0.25% n.s., d1_60
  −2.67%, d21_60 −2.92% (significant reversal; after-close events
  d1_60 −4.11%).
- Backtest: H20 T3 +4.6% vs SET50 +4.4% (+0.3%); H60 T3 +16.7% vs
  +8.0% (+8.6%) — but shifted-date placebo per-trade gross +2.10% >
  real +1.54% (73% of shifts beat real, p_beat=0.44), label-perm
  p_beat=0.16 → momentum/selection effect, not announcement PEAD.

## Deliverables

- Report: `docs/reports/2026-12-18-set-pead-study.md` +
  `docs/reports/set-pead-study-2026-12-18.json`
- SSOT trail: `docs/ssot/jobs/lab/2026-12-18-set-pead-study.yml`;
  `docs/ssot/idea-register.yml` entry `set-pead` stage=verdict-dead +
  experiment_counts.
- Data artifacts (gitignored, in worktree):
  `experiments/fdi-sector-impact/data/pead_*` incl. scored events CSV,
  summary/backtest JSONs, equity curves, trade logs,
  `pead_yahoo/earnings_dates.json`.
- Committed on branch `dispatch/25691218-194129-tony-approved-direction-chat-2`
  (scripts + report + SSOT only; data/ is gitignored by design).

## How to verify

```
cd experiments/fdi-sector-impact
python3 research/pead_event_study.py   # rebuilds data/pead_summary.json
python3 research/pead_backtest.py --holds 20,60 --boot 200 --placebo 1
```
Requires `data/set_stocks/*.csv`,
`../gold-thb-usd-causality/data/set50_factsheets/`, and
`data/pead_yahoo/earnings_dates.json` (already fetched in worktree).
Numbers in the report match `data/pead_summary.json` and
`data/pead_backtest.json`.

lessons:
- Fixed ±126td shifted-announcement placebos are useless for quarterly events — they land exactly on the adjacent report and get excluded (n=2); draw per-event offsets in ±[15,50]td instead.
- Era-matched random-date placebos must match the real basket's event count — 1 random date/ticker yields ~49 rows vs 250 real trades, different capital deployment, confounded totals; generate K≈3/ticker.
- A sliced-window daily sim needs ONE shared (lo,hi) window passed to every variant — per-subset windows misalign the T3−T1 spread subtraction and benchmark comparisons.
- pandas pct_change(fill_method=...) is deprecated; ffill the price panel first, then pct_change(fill_method=None).
- PEAD lesson for SET: the anomaly is the announcement reaction itself (d0–p5) plus pre-announcement drift; close-of-t0 entry forfeits it and days 21–60 significantly reverse — check post-entry windows BEFORE building the tradeable leg.
