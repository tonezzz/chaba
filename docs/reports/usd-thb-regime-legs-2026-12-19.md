# USD/THB — regime change points & step-leg analysis (2026-12-19)

Request (tony, 2026-12-19): "usd/thb now is very high. how can we analyze
what changes against each steps of going up/down? how can we find the
price at the change point? let's see if we can explore findout anything
digging out of our extensive data & research."

Captured: focus-inbox `2026-12-19-134615-report-request.yml` (tag
`report-request`). Analysis scripts: `.dispatch-scratch/usdthb_*.py`.

## Data

- `experiments/gold-thb-usd-causality/data/usd_thb.csv` (Yahoo `THB=X`,
  daily OHLC, 2014-11-07 → 2026-12-14 committed) **extended live to
  2026-12-18** via the same Yahoo chart endpoint collect.py uses
  (5 rows added in-memory; tracked CSV left untouched — see Freshness).
- Cross-checks: ECB reference rates via frankfurter.app confirm the
  2022-10 plateau ~38.1–38.3 (the all-time high is real, not a bad
  tick); FRED `DEXTHUS` agrees with Yahoo within ~0.1% on recent rows.
- Drivers pulled fresh: `DX-Y.NYB` (DXY, ~12y), `GC=F` (gold),
  `EURUSD=X` (inverted to USD→EUR), FRED `DTWEXBGS` attempted (FRED
  tarpit-dropped urllib mid-session — DXY used instead).

## Where "very high" actually sits

| metric | value |
|---|---|
| latest close (Fri 2026-12-18) | **34.03** (spot ~34.20 intraday per Thai press) |
| 12y range | 29.75 – **38.327** (ATH 2022-10-14) |
| percentile of all daily closes | **64.5%** |
| vs current regime (since 2025-04-11) | mean 32.63, range 30.90–34.85 → price at **top of regime** |
| press framing | "weakest baht since April 2025" / "20-month low" (Bloomberg, Nation, 12-18) |

So: high *for the current regime*, mid-range for the 12y sample. The
34.85 print (2025-04-08, tariff-shock week) is the level to beat for a
true regime-break; 2022's 38.3 is the all-time ceiling.

## Method 1 — level change points (binary segmentation on log price)

Splits the 12y series into mean-shift regimes (min ~120d/segment,
SSE-gain threshold). **The "price at the change point" = the close on
the boundary date:**

| # | regime window | mean | min–max | **change-point price** |
|---|---|---|---|---|
| 1 | 2014-11 → 2015-07 | 32.97 | 32.32–34.02 | **34.02** (2015-07-14) |
| 2 | 2015-07 → 2017-07 | 35.19 | 33.89–36.55 | **33.92** (2017-07-13) |
| 3 | 2017-07 → 2019-01 | 32.53 | 31.11–33.75 | **31.89** (2019-01-15) |
| 4 | 2019-01 → 2021-07 | 31.09 | 29.75–33.01 | **32.78** (2021-07-16) |
| 5 | 2021-07 → 2022-04 | 33.19 | 32.09–34.09 | **34.09** (2022-04-25) |
| 6 | 2022-04 → 2025-04 | 35.10 | 32.29–**38.33** | **33.83** (2025-04-10) |
| 7 | 2025-04 → now | 32.63 | 30.90–34.85 | current, unresolved |

Reading: baht regimes are multi-year, not monthly. Regime 6 (2022–25)
was the weak-baht era (post-COVID dollar strength + BOT behind the
curve); regime 7 is a stronger-baht era that is now testing its upper
boundary.

## Method 2 — step legs (zigzag, 2% reversal threshold)

Each confirmed pivot = one "step". Major legs since 2024 with the
concurrent driver moves (DXY%, gold %, USD→EUR% over the same window):

| leg | THB | DXY | XAU | USD/EUR |
|---|---|---|---|---|
| 2024-04-30→05-17 | −2.89% | −1.67 | +4.97 | −1.85 |
| 2024-06-26→09-27 | **−12.58%** | −5.31 | +15.34 | −4.35 |
| 2024-09-27→11-14 | **+8.22%** | +6.22 | −3.57 | +6.04 |
| 2025-03-04→04-08 | +4.12% | −2.63 | +2.38 | −3.01 |
| 2025-04-08→05-06 | **−6.48%** | −3.61 | +14.47 | −3.67 |
| 2025-07-31→09-12 | −3.36% | — | — | — |
| 2025-10-21→2026-01-27 | −5.76% | −2.74 | +23.69 | −3.67 |
| 2026-02-12→03-26 | +6.33% | +3.06 | −11.56 | +2.97 |
| 2026-04-17→07-23 | +5.96% | +3.39 | −17.00 | +3.40 |
| 2026-07-23→08-21 | −3.34% | −2.59 | +15.56 | −2.58 |
| **2026-08-21→12-18** | **+4.16%** | **+7.58** | **−21.42** | **+8.84** |

Pattern that jumps out: **the big THB down-legs (baht weakening)
coincide with gold ripping** (Jun–Sep 2024: XAU +15% while THB
−12.6%; Apr–May 2025: XAU +14.5%, THB −6.5%; Oct 2025–Jan 2026: XAU
+23.7%, THB −5.8%). Gold and USD/THB are the same trade — global
liquidity/risk impulse hitting both. The current leg breaks that mold:
gold is *down* 21% while the baht weakens — this is a
Thailand-specific move, not the global-dollar/gold channel.

## What changes at each step — driver attribution

Daily-return correlations of ΔUSD/THB vs drivers, by era:

| window | corr(DXY) | corr(XAU) | corr(USD/EUR) | OLS R² (3-factor) |
|---|---|---|---|---|
| 2019–2021 | +0.33 | −0.33 | +0.31 | 17% |
| 2022–2024 | **+0.61** | −0.52 | +0.55 | **46%** |
| 2025–2026 | +0.57 | −0.45 | +0.59 | 44% |
| 2026-08-21→12-18 (current leg) | +0.28 | −0.26 | +0.46 | 33% |
| 2026-10-28→12-18 (latest grind) | **−0.09** | +0.08 | +0.39 | — |

- **2022–2024**: the baht was a pure dollar story — DXY alone explains
  ~37% of daily THB variance.
- **Current leg (Aug→Dec)**: broad USD explains much less; THB +4.2%
  actually *underperformed* the broad dollar (+7.6% DXY, +8.8% vs EUR)
  → baht was relatively resilient vs peers.
- **Latest 7 weeks (since the 33.77 pivot on Oct-28)**: DXY correlation
  ≈ 0. The grind from 33.77 → 34.03 is **domestic**: per Bloomberg/
  Nation (12-18) foreigners pulled **>17B THB from Thai stocks+bonds**,
  tourism slowed, and the US–Thailand rate gap keeps widening
  (Nation: "wider Thai-US rate gap could push baht to 34.50").
  This week's Fed/ECB/BOE/BoJ meetings + Middle-East-war risk are the
  scheduled catalysts; KBANK's week-ahead box is 33.80–34.50.

## The change points that matter now (actionable levels)

- **33.77** — Oct-28 pivot; loss of it re-opens the Aug-21 leg.
- **34.07/34.10** — Dec-11/15 local high = 52-week high; the level
  spot already tagged (34.20) on 12-18.
- **34.50** — sell-side consensus target (Nation, KBANK box top).
- **34.85** — Apr-2025 regime high; above it = regime 7 breaks into
  regime-6 territory.
- **32.29 / 30.90** — regime-6 floor / Jan-2026 low = downside
  change points if the outflow impulse reverses.

## Caveats

- Zigzag pivots are ex-post: a "change point" price is only confirmed
  after a ≥2% reversal; intraday extremes differ from closes.
- Binary segmentation finds *level* regimes, not event dates — boundary
  prices are ±days fuzzy.
- `usd_thb.csv` in this exec checkout ends 2026-12-14 while Yahoo is at
  12-18/19 — the `gold-thb-usd-lab` daily job is not appending here
  (no `gold-thb-usd-lab.timer` installed under systemd user/system on
  tony-dell; last committed touch 12-15). Same class of staleness as
  card lab-usd-thb-stale-since-1206 but a different cause — **filed as
  follow-up**. Analysis above used a fresh fetch, not the stale file.
- Sentiment series (`news_sentiment_thb.csv`) don't exist in this
  checkout's data dir — event attribution above is price+driver based;
  wiring the THB news-sentiment feed into per-leg scoring is the
  natural next step (news_sentiment.py already emits it where the lab
  job actually runs).
