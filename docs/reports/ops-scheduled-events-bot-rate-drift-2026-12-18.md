# Scheduled-events anomaly 5 — BOT rate-decision drift on rate-sensitive sectors

**Date:** 2026-12-18 · **Card:** ops-scheduled-events-alpha (OPS-2609)
**Script:** `experiments/fdi-sector-impact/research/bot_rate_drift.py`
**Data:** `experiments/fdi-sector-impact/data/bot_rate_drift.json` +
`_events.csv`; BOT decisions from official policy-rate XLSX
(`data/bot_policy_rate.xlsx`, scraped bot.or.th 2026-12-18).

**Honest caveat (per card spec):** rate decisions are the most
watched scheduled events in Thai finance — the headline reaction is
definitionally arbitraged; only second-order sector asymmetries
could remain.

## Scope note on "BOT/SEC"

The card's "BOT/SEC meeting windows" is read as **BOT MPC rate
decisions** — the Thai SEC sets no policy rate (it regulates
issuers). US FOMC was already tested: anticipation drift NULL in
`event-calendar-2026-12-15.md` (FOMC m60_0 XLU +3.07% vs placebo
+2.74%, p=0.13) and all 10 fomc→TH rules failed the preposition
backtest (`2026-12-18-scheduled-event-preposition-backtest.md`).
This study covers the TH side: post-decision drift on
rate-sensitive baskets.

## Events & method

- 37 past MPC decisions 2021-02-03 → 2026-10-28 (2026-12-23 is the
  announced future meeting, excluded), labeled from the official
  BOT table: **23 holds, 8 hikes (2022-08→2023-09), 6 cuts
  (2024-10→2026-02)**.
- Baskets (sector_map.yml): **banks** (BBL KBANK SCB KTB BAY TTB
  TISCO TCAP), **estates** (property proxy: AMATA WHA WHART LH AP
  SPALI AWC), **utilities** (PTT PTTEP PTTGC TOP BCP), plus
  **SET50** index level.
- Market-model CAR vs SET (est [−60,−11], min 30 obs); windows
  m5_0/d0/p5/p10/p20/p63/m5p20.
- Placebo: same basket, CAR at t0 ±63/±126 trading days.

## Results (CAR means; placebo d0 ≈ 0)

| basket | all d0 / p20 | hold d0 / p20 | hike d0 / p20 | cut d0 / p20 |
|---|---|---|---|---|
| SET50 | +0.01% / −0.03% | +0.02% / +0.07% | −0.00% / −0.14% | −0.01% / −0.26% |
| banks | −0.01% / +0.07% | +0.13% / +0.37% | +0.02% / +0.41% | **−0.53% / −1.50%** (t=−1.2/−1.8) |
| estates | +0.11% / −0.02% | +0.24% / −0.41% | −0.36% / +1.63% | +0.23% / −0.78% |
| utilities | −0.23% / −0.01% | −0.13% / −1.24% | −0.06% / +1.11% | **−0.82% / +2.97%** (t=−2.4/+1.0) |

Direction spreads (hike−cut, the rate-sensitivity test): banks p20
+1.9%, estates p63 +6.0%, utilities p20 −1.9% — **inconsistent sign
across baskets and windows**; with n=8 hikes / n=6 cuts none of
these is distinguishable from noise.

## Verdict

**NULL / underpowered.** No decision-day or post-decision drift on
rate-sensitive sectors survives: all-meeting CARs are ~0, hold
meetings are inert as expected, and the only directional hint —
cut-day weakness in banks (−0.53% d0) and utilities (−0.82% d0,
t=−2.4) — rests on **n=6 cuts**, reverses by p20 in utilities
(+2.97%), and is economically ambiguous anyway (BOT cuts in this
sample mostly responded to growth slowdown, not easing cycles —
the growth scare, not the rate, drives the sign). Consistent with
the event-calendar finding (`car_signal: false` for bot_mpc) and
the preposition backtest NULL.

With only ~2 rate changes/year going forward, this lane cannot
accumulate statistical power quickly; the machinery
(`bot_rate_drift.py` + the official decision XLSX join) stays
rerunnable as the calendar extends.
