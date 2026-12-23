# Scheduled-events alpha — consolidated verdicts (OPS-2609 / ops-scheduled-events-alpha)

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha
**Directive:** Tony 2026-12-15 — predictable/scheduled events are the
most arbitraged class; the edge, if any, lives in second-order
effects. This card covers events with KNOWN TIMING; siblings
OPS-2558 (incident catalog) and OPS-2565 (election windows) cover the
other lanes.

## Verdict table

| # | anomaly | verdict | headline stat | tradeable? |
|---|---------|---------|---------------|------------|
| 1 | SET index reconstitution | **WEAK — short-side only** | tradeable variant +1.65%/review t=3.2 but placebo-corrected alpha ~+0.6%; concentrated in drop-short leg | marginal — input to LS overlay, not standalone |
| 2 | calendar effects | **MOSTLY NULL — one survivor** | TOM/pre-holiday/quarter-end all fail placebo; Dec tax-loss loser−winner spread −1.59%/yr vs −0.49% other months (t=−2.1, 15/21y negative) | tilt/overlay input; January rebound NOT confirmed |
| 3 | PEAD | **NULL (tradeable)** | surprise→CAR real at announcement (+2.51% T3−T1 d0, cohort t=7.5) but post-entry windows reverse; net-of-cost backtest no edge | no |
| 4 | dividend ex-date | **REAL anomaly, thin margin** | pre-ex run-up +0.86%/10td placebo-clean (t_diff=−6.9), yield-scaled, growing post-2017; ex-drop mechanical; post-ex fade −0.9%/10td | ~breakeven gross vs 0.7% RT — informs dividend-capture timing, not a standalone trade |
| 5 | BOT rate-decision drift | **NULL / underpowered** | 14 rate changes in 37 meetings; cut-day banks d0 −0.53% (t=−1.2, n=6), utilities d0 −0.82% (t=−2.4, n=6); signs inconsistent across windows | no |

## Per-anomaly reports

- `ops-scheduled-events-index-reconstitution-2026-12-18.md` —
  canonical study: `set-index-reconstitution-2026-12-16.md` (OPS-2624)
- `ops-scheduled-events-calendar-effects-2026-12-18.md` — **new**
  (`research/calendar_effects_scan.py`)
- `ops-scheduled-events-pead-2026-12-18.md` — canonical study:
  `2026-12-18-set-pead-study.md` (OPS-0137)
- `ops-scheduled-events-dividend-exdate-2026-12-18.md` — **new**
  (`research/dividend_exdate_study.py`)
- `ops-scheduled-events-bot-rate-drift-2026-12-18.md` — **new**
  (`research/bot_rate_drift.py`)

## What survives, honestly

1. **December tax-loss cross-sectional tilt** (anomaly 2): SET50
   members that lost in November underperform winners by an extra
   ~1.1%/month in December vs the same spread in other months
   (t=−2.1). Negative in 15/21 years. This is a *positioning* edge —
   underweight November losers into December — not a trade; the
   January rebound leg failed (+0.3% n.s.).
2. **Dividend capture run-up + unwind** (anomaly 4): real,
   placebo-clean, yield-scaled, and *growing* (post-2017 retail
   flow). Best gross window +0.86%/10td vs ~0.70% RT costs — margin
   is thin; the durable use is timing dividend-capture entries for
   income books and flagging over-dropped names (−2.0%/20td
   continuation) as avoid/short-watch candidates.
3. **Index-reconstitution short leg** (anomaly 1, sibling): the only
   tradeable remnant — short announced drops into the effective
   date — earns in down markets (SET mom6<0: +3.8%/event t=5.0) but
   carries borrow/recall risk.

Everything else — turn-of-month, pre-holiday, quarter-end,
post-earnings drift, BOT meeting drift — is arbitraged flat on SET
at daily frequency with our cost model.

## Method note

New studies reuse the OPS-2565/2558 event-study conventions:
market-model CAR (est window [−60,−11], min 30 obs) vs SET index,
all-days or date-shifted placebos, cluster-t by event date/month/
year, early/late decay splits. Prices: `set_pit_stocks` PIT tree
(through 2026-12-17); dividends/ex-dates:
`trading-strategy-eval/corporate-actions-v1.jsonl`; BOT decisions:
official BOT policy-rate XLSX (scraped 2026-12-18,
`experiments/fdi-sector-impact/data/bot_policy_rate.xlsx`).
Scripts: `experiments/fdi-sector-impact/research/{scheduled_events_lib,
calendar_effects_scan,dividend_exdate_study,bot_rate_drift}.py`;
machine-readable output in `experiments/fdi-sector-impact/data/`
(gitignored lab data).
