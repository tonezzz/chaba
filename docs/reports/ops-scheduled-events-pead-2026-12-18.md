# Scheduled-events anomaly 3 — post-earnings-announcement drift (PEAD)

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha (OPS-2609)
**Canonical deliverable:** `docs/reports/2026-12-18-set-pead-study.md`
+ `set-pead-study-2026-12-18.json` (card lab-set-pead-study, OPS-0137)
**Eval code:** `experiments/fdi-sector-impact/research/pead_*.py`

This anomaly was fully tested by a same-day sibling dispatch; this
file records the verdict for the OPS-2609 anomaly checklist.

## Verdict (carried forward): NULL for tradeable PEAD

- **The surprise→return relation is real at the announcement
  horizon.** Yahoo estimate-surprise terciles (n=746 events, 49
  tickers, 19 cohorts, 2022Q1–2026Q2): T3−T1 CAR spread **+2.51% on
  announcement day** (cohort t=7.49, perm p<0.001), **+3.58% over
  days 0–5** (p<0.001), +2.75% over 0–20 (perm p=0.0075).
- **But the drift is front-loaded then reverses.** Tradeable
  post-entry windows (enter close of t0): d1–5 +1.07% (n.s.),
  d1–20 +0.25% (n.s.), **d1–60 −2.67%**, **d21–60 −2.92%** — the
  spread significantly *reverses* after ~3 weeks. After-close
  announcements (71% of events) drive this: their d1–60 spread is
  **−4.11%**.
- **Pre-announcement drift exists:** m5_0 T3−T1 = **+2.93%**
  (perm p<0.001) — returns concentrate *before/at* the announcement
  (informed trading / surprise–momentum correlation), not after.
- **Backtest net of 0.70% RT: no edge.** LONG top-surprise-tercile
  basket: H20 +0.3% excess vs SET50; H60 +8.6% excess but the
  shifted-date placebo earns the same or more (73% of shifts beat
  real; p_beat=0.44) — a stock-selection/momentum effect, not an
  announcement-date effect.

## Assessment vs card spec

SET filing/earnings dates are semi-scheduled; the OPS-2565/2558
event-study template ([pre,post] windows, abnormal vs matched
non-event, per-name splits, PIT prices) was applied, plus a
tradeable backtest with costs and three placebo families. The
KNOWN_PITFALLS warning was borne out exactly: the anomaly is the
announcement reaction + pre-announcement drift; a close-of-t0
entry forfeits it and days 21–60 significantly reverse. **NULL**
for a tradeable PEAD strategy.
