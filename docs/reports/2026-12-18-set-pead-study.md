# SET PEAD — post-earnings-announcement drift on the Stock Exchange of Thailand

**Date:** 2026-12-18 · **Card:** lab-set-pead-study (OPS-0137)
**Direction:** Tony-approved 2026-12-18 — after 4 NULLs on
events/news/flow, test anomalies with structural causes. PEAD prior is
strongest in the literature; SET untested; infra complete.

## TL;DR — VERDICT: NULL for tradeable PEAD (real announcement-window signal, no harvestable drift)

- **The surprise→return relation is real and strong at the announcement
  horizon.** Yahoo estimate-surprise terciles (n=746 events, 49 tickers,
  19 cohorts, 2022Q1–2026Q2) produce a T3−T1 CAR spread of **+2.51% on
  announcement day** (cohort t=7.49, label-permutation p<0.001),
  **+3.58% over days 0–5** (p<0.001), **+2.75% over days 0–20**
  (perm p=0.0075). Date-shifted placebos show smaller |CAR| at short
  windows; the spread — not just volatility — is date-specific.
- **But the drift is front-loaded and then reverses.** Tradeable
  post-entry windows (enter at close of t0, after the announcement
  reaction is forfeited): d1–5 +1.07% (perm p=0.13, n.s.), d1–20
  +0.25% (n.s.), **d1–60 −2.67%** and **d21–60 −2.92%** — the spread
  significantly *reverses* after ~3 weeks. After-close announcements
  (71% of events) drive this: their d1–60 spread is **−4.11%**.
- **Backtest net of 0.70% RT costs: no tradeable edge.** LONG top-
  surprise-tercile basket, FRACTION=0.04/trade, holds 20/60td:
  - H20: T3 total +4.6% vs SET50 +4.4% (**+0.3% excess**); per-trade
    gross +0.41%, net ≈ 0. Perm p_beat=0.08 but vs SET50 nothing.
  - H60: T3 total +16.7% vs SET50 +8.0% (+8.6% excess) — **but the
    shifted-date placebo earns the same or more** (per-trade gross
    +2.10% vs real +1.54%; 73% of shifts beat real; portfolio
    p_beat=0.44) and label-permutation is n.s. (p_beat=0.16). The
    return is a *stock-selection/momentum* effect (high-surprise names
    are recent winners), **not an announcement-date effect**.
- **Pre-announcement drift exists**: m5_0 (days −5..0) T3−T1 = **+2.93%**
  (perm p<0.001). Combined with the shifted-placebo result, returns
  concentrate *before/at* the announcement — consistent with informed
  trading or surprise–momentum correlation — not after it.

**Bottom line:** SET exhibits a textbook PEAD *signature* around
earnings (surprise terciles sort announcement-window CARs monotonically,
placebo-clean), but the anomaly is the announcement reaction itself plus
early drift that mean-reverts by week 3–9. A close-of-t0 entry — the
only lookahead-free timing — captures none of it net of costs. **NULL.**

## Method

Scripts (all new, this card):
- `experiments/fdi-sector-impact/research/pead_build_events.py` —
  earnings-event builder: SET newswire F45 "สรุปผลการดำเนินงาน" items →
  (ticker, announce, fiscal endDate, quarter label, as-reported EPS)
  joined to the `set50_factsheets` xlsx panel for EPS/NP YoY and SUE.
- `experiments/fdi-sector-impact/research/pead_event_study.py` —
  market-model CAR engine (`event_study.py` machinery, bench=SET index,
  est window −60..−11, min 30 obs) + Yahoo `earnings_dates` merge +
  tercile scoring + placebos + inference.
- `experiments/fdi-sector-impact/research/pead_backtest.py` — tradeable
  daily sim (close-of-t0 entry, H-trading-day hold, FRACTION sizing,
  0.35%+0.35% costs) + 3 placebo families.

### Universe & calendar (done-when: ≥40 tickers × ≥8 quarters)

- **1,003 earnings events**, 50 tickers, 19 fiscal cohorts
  (2022Q1–2026Q2), t0 span 2022-01-14 → 2026-06-02. Per-year: 216/223/
  225/225/114 (2022–2026). Source: SET newswire index
  (`set50_factsheets/news_index_pre2023.jsonl`, 13.8k items) filtered to
  F45 operating-result summaries; fundamentals cross-checked against
  `xlsx_panel.jsonl` (as-reported EPS, **no restated figures** — F45 is
  the filing-time number).
- Timestamps retained: 70.7% after-close (≥16:30 or non-trading day),
  rest intraday/before-close.

### Surprise definition (pre-registered)

Primary = **Yahoo estimate surprise** `yf_surprise = (eps_act −
eps_est)/|eps_est|` from `quoteSummary earnings` (`.BK` crumb fetch,
`data/pead_yahoo/earnings_dates.json`), matched to the newswire event
within ±12 days. Coverage: **746/1,003 events (74%), 49 tickers** —
well above the 30% threshold, so the estimate-surprise variant is
primary per the card. Fallbacks scored for robustness: `eps_yoy`
(as-reported EPS vs year-ago, n=587) and `sue` (n=290, mostly n.s.).
Terciles are ranked **within fiscal cohort** (cross-sectional per
announcement cluster), so each cohort contributes T1/T2/T3.

### t0 / lookahead conventions (pre-registered)

- after-close or non-trading-day announce → t0 = first trading day
  **strictly after** the announce date; intraday → announce date itself
  if trading.
- CAR windows (trading-day offsets from t0): d0=[0,0], p5=[0,5],
  p20=[0,20], p63=[0,63], m5_0=[−5,0], plus tradeable post-entry
  d1_5/d1_20/d1_60/d6_20/d21_60.
- Market model vs SET index (α+β estimated on [−60,−11]); CAR =
  realized − expected.
- Inference: cohort-level T3−T1 spread t-tests (n_cohorts=18–19) +
  label-permutation p-values (terciles shuffled within cohort) +
  shifted-announcement date placebos (±126td, EXCL=10td).
- Backtest enters **at close of t0** — forfeits all of day t0 (the
  bulk of the reaction for after-close events lands on t0 itself).
  Conservative by construction; no lookahead.

## Results — event study (`data/pead_summary.json`)

PRIMARY variant `yf_surprise`, n=746, terciles T1=243/T2=250/T3=253:

| window | T1 mean CAR | T2 | T3 | T3−T1 pooled | cohort t | perm p |
|---|---|---|---|---|---|---|
| m5_0 (−5..0) | −1.29% | −0.16% | +1.64% | **+2.93%** | 7.27 | <0.001 |
| d0 | −1.25% | −0.07% | +1.25% | **+2.51%** | 7.49 | <0.001 |
| p5 (0..5) | −1.76% | −1.23% | +1.82% | **+3.58%** | 6.19 | <0.001 |
| p20 (0..20) | −1.63% | −1.15% | +1.13% | **+2.75%** | 2.81 | 0.0075 |
| p63 (0..63) | +0.60% | −1.87% | +0.25% | −0.35% | −0.36 | 0.58 |
| d1_5 (1..5) | −0.51% | −1.16% | +0.56% | +1.07% | 2.95* | 0.13 |
| d1_20 (1..20) | −0.37% | −1.08% | −0.13% | +0.25% | 0.60 | 0.41 |
| d1_60 (1..60) | +1.31% | −1.90% | −1.36% | **−2.67%** | −1.57 | 0.92† |
| d6_20 (6..20) | +0.13% | +0.08% | −0.69% | −0.82% | −0.81 | 0.90† |
| d21_60 (21..60) | +1.68% | −0.82% | −1.23% | **−2.92%** | −2.70 | 0.98† |

\* cohort t on raw CARs; † perm p_ge high = real spread in the
*negative* tail → significant reversal.

Robustness variants: `eps_yoy` (n=587) shows the same shape weaker
(d0 +1.26% p<0.001, p5 +1.26% p=0.011, then negative/reversed);
`sue` (n=290, 9 cohorts) mostly n.s. The Yahoo-estimate variant is the
cleanest and is the pre-registered primary.

**After-close split** (the tradeable-relevant cut): after-close events
(n=514) — d0 +2.91%, p5 +3.68%, p20 +2.59%, but **d1_20 −0.32%,
d1_60 −4.11%**. Intraday events (n=232) — d0 +1.49%, d1_60 +0.33%.
The reversal is an after-close-announcement phenomenon.

**Placebo check**: shifted-announcement |CAR| means are comparable to
real at long windows (p63: real 15.8% vs placebo 15.4%) — single-name
CARs are noisy; the *tercile spread* is what carries the signal, and it
is permutation-clean at short windows.

## Results — tradeable backtest (`data/pead_backtest.json`)

LONG-only (single SET names can't be short; BCAP inverse ETFs are
SET50-index level only — OPS-0111). Entry at close of t0, hold H td,
exit at close; FRACTION=0.04 per trade (~13–25 concurrent), costs
0.35% buy + 0.35% sell. Benchmarks: SET50 and SET buy-and-hold over the
same window. Window per H spans all scored events.

| variant | H | total | ann. | Sharpe | n trades | vs SET50 | vs SET |
|---|---|---|---|---|---|---|---|
| T3 | 20 | +4.6% | +1.1% | 0.25 | 253 | **+0.3%** | +9.3% |
| T2 | 20 | −4.1% | −1.0% | −0.21 | 250 | −8.5% | +0.7% |
| T1 | 20 | −13.2% | −3.2% | −0.57 | 243 | −17.6% | −8.9% |
| ALL | 20 | −6.9% | −1.6% | −0.19 | 512 | −11.2% | −2.2% |
| T3 | 60 | +16.7% | +3.5% | 0.42 | 250 | **+8.6%** | +21.0% |
| T2 | 60 | −10.4% | −2.4% | −0.29 | 245 | −18.5% | −6.1% |
| T1 | 60 | −5.0% | −1.1% | −0.11 | 239 | −13.0% | −0.7% |
| ALL | 60 | +14.8% | +3.2% | 0.26 | 398 | +6.8% | +19.1% |

Per-trade (gross/net of the 0.70% RT): H20 T3 +0.41%/−0.01%;
H60 T3 +1.54%/+0.78%. The T3−T1 ordering is monotone at both holds —
the cross-sectional sort is real — but see placebos.

**Placebos** (200 boots each, T3 strategy):

| hold | shift-date p_beat | label-perm p_beat | era-random p_beat |
|---|---|---|---|
| H20 | 0.665 | 0.080 | 0.170 |
| H60 | **0.440** | 0.160 | 0.010 |

- H20: real T3 (+4.6%) *loses* to shifted-date placebos (mean +7.1%) —
  announcement timing is worse than nearby random dates.
- H60: headline +8.6% excess vs SET50 looks good until decomposed —
  per-trade gross on **shifted dates = +2.10% vs real +1.54%** (73% of
  shifts beat real; portfolio p_beat=0.44 = coin flip). Label-perm
  n.s. (0.16). The edge is "own recent earnings-beaters", not "drift
  after the announcement". (Era-random p_beat=0.010 is exposure-
  confounded — random baskets deploy less capital; reported for
  completeness, not as evidence.)
- Note the placebo geometry caveat: shifted entries at −15..−50td are
  often *pre-announcement*, so they capture the day-0 pop the real
  strategy forfeits — which is exactly the point: the return lives at
  the announcement, not after it.

## Caveats / lookahead traps checked

- **Estimate vintage**: Yahoo `eps_est` is the consensus snapshot served
  today; for 2022–23 events it should be the final pre-announcement
  consensus, but Yahoo does not guarantee vintage — mild risk the
  surprise is partly restated. Mitigant: eps_yoy/SUE variants (built
  from as-reported F45 + xlsx panel) show the same short-window shape.
- **No restated earnings**: event EPS comes from the F45 newswire item
  (filing-time); YoY baseline may itself have been restated — small.
- **t0 convention is conservative**: close-of-t0 entry forfeits day t0
  entirely; before-open announces still lose the morning session. Any
  residual edge would be *understated*, strengthening the NULL.
- **m5_0 pre-drift** (+2.93%, p<0.001) is not lookahead by construction
  (window precedes t0) but likely reflects anticipation/informed flow
  or surprise–momentum correlation; either way it is not harvestable
  without knowing the surprise sign ex-ante.
- **Clustered events**: same-week cohorts share market moves; inference
  uses cohort-level spreads + permutation, not naive pooled t-stats.
- **Costs**: 0.70% RT is the house model; SET odd-lot/impact costs for
  SET50 names are likely lower, which would not rescue H20 (+0.3%
  excess) and only marginally helps H60 — which fails on placebo
  geometry anyway.

## Reproduce

```
cd experiments/fdi-sector-impact
python3 research/pead_build_events.py     # -> data/pead_events.csv, pead_fundamentals.csv
python3 research/pead_event_study.py      # -> data/pead_*_scored.csv, pead_summary.json
python3 research/pead_backtest.py --holds 20,60 --boot 200 --placebo 1
#                                          -> data/pead_backtest.json, pead_bt_*.csv
```

Requires `data/set_stocks/*.csv` (price panels),
`../gold-thb-usd-causality/data/set50_factsheets/` (news index + xlsx
panel + api JSONs), `data/pead_yahoo/earnings_dates.json` (fetched via
Yahoo quoteSummary crumb flow). pandas/numpy/scipy only — no yfinance.

## Artifacts

- `experiments/fdi-sector-impact/data/pead_events_scored.csv` (1,003
  events × CARs × surprises × terciles)
- `experiments/fdi-sector-impact/data/pead_summary.json` (event-study
  inference), `pead_placebo.csv`, `pead_scored_{yahoo,epsyoy}.csv`
- `experiments/fdi-sector-impact/data/pead_backtest.json`,
  `pead_bt_{T3,ALL}_H{20,60}.csv`, `pead_bt_trades_H{20,60}.csv`
- Report JSON mirror: `docs/reports/set-pead-study-2026-12-18.json`
