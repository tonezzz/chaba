# Event-calendar analysis — timing regularity + anticipation drift vs placebo

**Date:** 2026-12-15 · **Card:** lab-event-calendar-analysis (follow-on to
OPS-2596/OPS-2607/OPS-2616)
**Trigger:** Tony — "some events are always on time or drift a little — plan
advance monitoring, catch the opportunity when it arrives; prove it with
history data."

## TL;DR

- **Timing regularity is proven for 4 of 8 classes.** BOT MPC (interval
  58.1±8.8d, CV 0.15), SET semi-annual index review (182.1±2.1d, CV
  **0.011**), Motor Expo Thailand (367.1±5.4d, CV **0.015**, week-of-year
  R=0.99), and FOMC (46.1±6.4d, CV 0.14) all recur on published calendars
  tightly enough to pre-compute watch windows weeks ahead.
- **Anticipation drift is mostly NOT confirmed.** Against an all-days CAR
  placebo grid (every valid trading day is a control date — the honest
  null for dense classes where ±60d exclusion would forbid the whole
  calendar), no scheduled class shows pre-event CAR different from
  random dates after FDR-style cell correction. **FOMC m60_0 XLU: real
  +3.07% vs placebo +2.74%, p=0.13** — the apparent "FOMC drift" is just
  unconditional volatility, exactly the KNOWN_PITFALLS trap.
- **One surviving anomaly — BOI approval days are anomalously CALM, not
  drifting.** construction m5_0 |CAR| 0.66% vs placebo 2.27% (p<0.0001,
  survives month-match p=0.004); banks m5_0 same direction. Consistent
  with BOI batches being anticipated/leaked — positioning happens before
  the PR drop, so there is no surprise drift to catch *on* the day.
  power m20_0 month-matched +6.8% vs +4.4% (p=0.013) is a weaker
  directional hint in the same family.
- **Bottom line for the card question:** advance *monitoring windows* are
  justified by the timing stats (4 classes → concrete windows below); the
  "catch the drift" half is only weakly supported — the tradeable edge,
  if any, is event-day/post-event reaction (prior study: utilities
  +2.83% p20), not pre-event drift.

## Method

Script: `experiments/fdi-sector-impact/research/event_calendar.py`;
class definitions + primary-source provenance:
`research/event_classes.yml`. 8 classes, 360 CAR cells, 2,555 real
event-window observations.

**Timing regularity** — per class, unique scheduled-kind past dates:
month histogram + chi-square vs uniform, ISO-week circular concentration
(R), successive-interval mean/std/CV, interval-trend regression,
early/late month-profile shift, day-of-year drift. Verdicts:
`scheduled` (calendar_known + CV≤0.45), `drifting` (calendar known but
realized dates wander, or quasi-regular CV≤0.6/month signal),
`irregular`, `insufficient` (n<6).

**Anticipation drift** — market-model CAR (event_study.py engine,
estimation window [-60,-11], min 30 obs) over extended pre-windows
m20_1/m60_1/m20_0/m60_0 + m5_0 reference. Placebo design: a CAR grid is
computed at **every** valid trading day per (market, basket) — the
all-days column is the placebo distribution; a month-matched subset
(same month-of-year, class-year range ±1) controls "always up in
December". Tests are bootstrap tests on **means** (B=4000), never on
|CAR| thresholds (|CAR|>2% fires ~88% of the time at random dates on
volatile names). Significance uses Bonferroni-style threshold
0.05/(baskets×windows×2 placebo kinds) per class — disclosed as
approximate FDR.

Data: TH siamchart EOD archive (~67 tickers + SET/SET50/SET100/SETHD/MAI
indexes through 2026-12-15); US Yahoo prices (SPY + 11 sector SPDRs +
GLD + AUDUSD=X, 2015→2026-12). `data/` is gitignored.

## Results — timing

| class | mkt | n | interval (d) | CV | verdict | watch window (next) |
|---|---|---|---|---|---|---|
| bot_mpc | TH | 37+1 ann. | 58.1±8.8 (42–70) | 0.152 | **scheduled** | 2026-12-23 (announced) → watch 12-10→12-31 |
| set_index_review | TH | 11 | 182.1±2.1 (178–185) | **0.011** | **scheduled** | ~2027-06-15 → watch 06-08→06-17 |
| motor_show | TH | 9 | 367.1±5.4 (364–380) | **0.015** | **scheduled** | ~2027-12-16 → watch 12-06→12-21 |
| fomc | US | 95 | 46.1±6.4 (41–91) | 0.139 | **scheduled** | ~2027-01-24 → watch 01-13→01-30 |
| boi_approval | TH | 10 | 135.8±174.8 (11–549) | 1.288 | irregular | none — react to PRs |
| fdi_data_center | TH | 9 | 122.9±127.6 | 1.039 | irregular | none |
| fdi_ev_chain | TH | 5 | — | — | insufficient | none |
| fdi_all | TH | 22 | 89.3±144.0 | 1.613 | irregular | none |

Notes: bot_mpc interval trend +0.49d/meeting (p=0.0002) reflects the
disclosed 8/yr→6/yr frequency regime change (2021→2022), not calendar
drift. fomc month chi2 p=0.019 is a mild tilt (modal Jun, 12.6% share)
with month-profile shift p=0.999 — stable, not actionable. motor_show
week_R=0.993: openings land in the same ISO week every year.
set_index_review 2026-06-17 and 2026-12-15 (today) verified against SET
announcements; the H1-2027 results dropped today.

## Results — anticipation CAR vs placebo (best cell per class)

| class | basket/window/placebo | n_real | real mean | plac mean | p_abs | verdict |
|---|---|---|---|---|---|---|
| bot_mpc | banks m5_0 all | 37 | +1.16% | +1.77% | 0.021 | null (below 0.005 threshold) |
| set_index_review | SET50 m20_0 month | 10 | +0.52% | +0.85% | 0.130 | null |
| motor_show | autos m5_0 all | **3** | +0.96% | +3.13% | 0.077 | underpowered |
| fomc | XLU m60_0 month | 95 | +3.07% | +2.74% | 0.130 | **null — no FOMC pre-drift** |
| boi_approval | construction m5_0 month | 11 | +0.66% (\|CAR\|) | +1.66% (\|CAR\|) | **0.004** | **survives — calm anomaly** |
| fdi_data_center | banks m5_0 all | 14 | +0.68% | +1.77% | 0.002 | fails cell correction |
| fdi_ev_chain | construction m5_0 all | 4 | +0.28% | +2.27% | 0.0015 | fails cell correction |
| fdi_all | construction m5_0 all | 19 | +0.89% | +2.27% | 0.001 | fails cell correction |

Secondary boi_approval cells: construction m5_0 all-days p<0.0001;
banks m5_0 month p=0.0195 (same calm direction); power m20_0 month
real +6.83% vs plac +4.37%, p_abs=0.013 / p_mean=0.058 — positive-drift
hint in the power/utilities cluster, marginal.

## Interpretation

- **"Always on time" — yes, provably.** Four classes have published
  calendars realized with CV ≤ 0.15 (two ≤ 0.015). Advance monitoring is
  cheap: the watch windows above are computable a year ahead.
- **"Drift a little" — mostly no, for scheduled macro events.** FOMC,
  BOT MPC, SET review, Motor Expo show no pre-event CAR distinct from
  the all-days placebo after correction. Where the prior FDI study found
  signal it was *post*-event drift (p20/p63), consistent with news
  absorption at/after announcement rather than anticipation.
- **BOI anomaly reframes the opportunity.** Unusually quiet pre-windows
  on BOI approval days (construction/banks) suggest the market positions
  *before* the PR batch — the "opportunity" for BOI-linked trades is
  positioning into the announcement, not reacting to drift after it.
  Falsifiable: forward-test whether pre-BOI-window returns (not |CAR|)
  differ from placebo in the 20d before approval days.

## Limitations / disclosures

- motor_show CAR is underpowered: autos basket = TOYOTA80+HONDA19 only
  (listed ~2023-24) → n_real=3 of 9 events. Timing verdict unaffected.
- All-days placebo contains ~3% event-day contamination (96 FOMC days of
  ~2,900 US days) — biases toward the null, disclosed as conservative.
- FOMC/BOT MPC windows overlap adjacent meetings (interval < 2×window);
  the market-model estimation window itself contains the prior meeting —
  symmetric for real and placebo dates, disclosed.
- boi_approval/fdi classes derive from catalog events_th.jsonl —
  catalog density (29 events/5y) remains the binding constraint from the
  parent study; classes auto-extend as the catalog grows.
- Multiple-testing: 360 cells across 8 classes; per-class threshold
  0.05/n_cells is Bonferroni-style, approximate — treat survivors as
  hypotheses, not proven edges.
- data/ outputs are gitignored; rerun:
  `cd experiments/fdi-sector-impact && .venv/bin/python research/event_calendar.py`

## Files

- `experiments/fdi-sector-impact/research/event_calendar.py` — analysis
- `experiments/fdi-sector-impact/research/event_classes.yml` — class
  definitions + primary-source provenance (BOT, SET, Motor Expo, FOMC)
- `experiments/fdi-sector-impact/data/event_calendar_{classes,car_cells,
  events}.csv`, `event_calendar_summary.json` (gitignored)
- `docs/ssot/jobs/experiments/2026-12-15-event-calendar.yml` — job trail
