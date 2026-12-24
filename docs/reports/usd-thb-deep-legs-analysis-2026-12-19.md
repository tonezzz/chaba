# USD/THB deep leg analysis — driver decomposition + intraday timing (2026-12-19)

> **Landing note (2026-12-25, card lab-land-usdthb-deep-py):** this is the
> original deep-legs analysis report, recovered verbatim from the
> tony-macbook exec checkout's
> `usd-thb-deep-legs-2026-12-19.md.local-20261219-200444` file. The
> canonical filename `usd-thb-deep-legs-2026-12-19.md` on master holds
> the *different* OPS-2684 jump-hazard report (name collision on
> 2026-12-19) — this file keeps the `-analysis` suffix to avoid
> re-colliding. Repeatable version of this analysis:
> `experiments/gold-thb-usd-causality/research/usdthb_deep.py`.

Follow-up to `usd-thb-regime-legs-2026-12-19` / `usd-thb-sentiment-wiring-weakpoints-2026-12-19`.
Deeper dig using tony-dell's richer datasets: `thb_x_1h.csv` (2024-12→now), `thb_x_15m.csv` (2026-10→now),
`dxy/xau/eur/msci_em/ftse` daily, FRED `dgs2`/`nominal10y`/`fedfunds`, jump-hazard THB-leg outputs.

## 1. Rate-gap decomposition — the current leg's engine

Leg `2026-08-21 → 2026-12-18` (32.67 → 34.19, +4.65%):

| driver | Δ over leg |
|---|---|
| USD/THB | **+4.65%** (baht weaker) |
| DXY | +7.73% |
| XAU | **−21.48%** |
| EUR (USD) | +9.45% |
| US 10y yield | +5.27% (4.74 → ~4.99) |
| US 2y yield | +13.44% (4.24 → 4.81) |
| Fed funds eff. | 3.63 → 4.14 (**+51bp — Fed hiking**) |
| MSCI EM | −14.63% |

BOT policy rate: **1.00%, held at the 2026-10-28 MPC, consensus hold on 2026-12-23 and through 2027**
(Kasikorn/Krungsri). Thailand CPI 3.13% (Nov, above 1–3% target but moderating), GDP slowing 2.6%→2.2%.

**Story**: the Fed is hiking while the BOT is pinned at 1.00% → the US–Thai rate gap widened ~51bp in
<4 months. Add >17B THB foreign outflows (stocks+bonds) and EM risk-off (MSCI EM −14.6%) and you get
mechanical baht weakness. Gold falling 21% removes the usual "gold bid = baht bid" hedge channel that
explained the 2024–25 legs — this leg is *not* a gold trade.
*(Second-pass caveat in §5b: the gap is the widest in the sample but statistically does not time THB
moves — background pressure, not signal.)*

## 2. DXY sensitivity collapsed — decoupling confirmed quantitatively

Rolling 120d beta of daily THB returns on DXY returns:

- 2024 avg: **0.77**; 2025→2026 avg: **0.78** — baht was a high-beta dollar trade.
- Latest (Dec-18): **0.34** — sensitivity roughly halved. Since the Oct-28 pivot the leg is
  Thailand-specific (rates gap + flows), not broad-dollar.

Beta on gold: −0.26 (2024) → −0.18 (2025-26) → −0.08 (latest) — also decaying.

## 3. Change-point prices — daily vs intraday

2% zigzag legs since 2024-06 with full driver deltas (see analysis output; key legs):

- `2026-04-17 → 07-23` THB +5.96% (baht weaker): DXY +3.39, US2y **+17.79**, US10y +10.56, XAU −17.0,
  EM +1.51 — a clean **dollar+yields leg**: Fed repricing lifted US rates while BOT stayed at 1.00%;
  gold fell 17% and baht still weakened → again *not* a gold trade. Rolling beta ~1.16 (high dollar sensitivity).
- `2026-07-23 → 08-21` THB −3.34% (baht stronger): XAU **+15.56**, DXY −2.59 — the one recent leg where
  the gold channel dominated (gold bid → baht bid). This is the pattern the current leg breaks.
- `2026-08-21 → 12-18` (current): see §1 — rate-gap + outflow leg.

Intraday extremes (Asia/Bangkok time, `thb_x_1h`):
- Leg low: daily-close pivot Aug-21 at 32.67, but **intraday low 32.56 printed Aug-24 09:00 BKK** —
  the real bottom was 3 sessions after the daily-bar pivot.
- Recent high: **34.26 at Dec-18 22:00 BKK** (US-session push); daily close 34.19.
- Dec-15/16 dipped to 33.94–33.95 before the push — the 34.0 area is being contested, not one-way.

## 4. When do big THB moves happen (hour-of-day, UTC)

2031 hourly bars with |ret| > 0.15% (2024-12→2026-12):

- **Hours 0–3 UTC (07:00–10:00 BKK)**: elevated — local session open + BOT fix window.
- **Hours 12–15 UTC (19:00–22:00 BKK = 08:30–11:30 ET)**: elevated — US data releases (CPI/NFP/FOMC).
- Big single prints: 2026-03-23 11:00–12:00 UTC −1.56%/−1.24% (US-data window), 2025-08-01 12:00 UTC −0.94%.

Practical read: **watch 07:00–10:00 and 19:00–22:00 Bangkok time** for change-point formation; the
Dec-18 high was set at 22:00 BKK, i.e. US-session.

## 5. Jump-hazard model state (thb leg, XAU/THB labels)

Latest rows (2026-12-18) of `jump_hazard_thb_{up,dn,abs2}.csv`: ensemble h5 scores ~0.90, EVT streaks
~30 days at the 0.90 saturation band — the model has been in a sustained elevated-hazard regime for
weeks (vol + drawdown features: `thb_rv60`, `thb_dd52`, `xaut_vov` dominate top features). Caveat:
labels are on **gold-in-baht** (xaut), not USD/THB direction — it measures baht-vol/gold-jump risk,
not "will USD/THB make a new high".

## 5b. Rate-gap deep test — honest negative result (added 2026-12-19, second pass)

Reconstructed BOT policy-rate step series (anchors: Sep–Nov 2025 eop = 1.50, Dec-2025 eop = 1.25,
Feb-2026 cut 1.25→1.00 confirmed; earlier cuts Oct-2024→1.50 approximated at Feb/Apr/Jun-2025 MPCs):

- Policy gap (fed funds − BOT): +2.58 (Oct-24) → +2.83 (mid-25) → **+3.14 (Dec-18, widest in sample)**.
- **But the gap does NOT predict THB**: corr(ΔTHB, Δgap) daily = **−0.04**; corr(THB 60d%, gap 60d chg) = **−0.02**;
  level corr = **−0.11**. During Oct-2024→Sep-2025 the gap sat at ~2.6–2.8 while USD/THB *fell* 33.2→31.6
  (baht strengthened) — BOT easing + tourism/current-account story dominated the gap.
- BOT decision-date event study (10 dates): 5d THB response has no consistent sign
  (+1.46, −0.80, −1.68, −1.13, +1.22, +1.61, −1.11, +0.45, +1.85, −0.03).

**Correction to §1 framing**: the widening US–TH gap is real and is the widest in the sample, and it is
the correct *background pressure* for the current leg — but it is **not a timing signal**. What actually
marks the leg is the *flow* side (foreign outflows) plus US-rate volatility. Implication for OPS-2684:
the `us_th_rate_gap` feature is still worth adding (level/regime context), but expect it to add
regime-conditioning value, not event-timing lift. A flow feature (SET foreign buy/sell) is likely the
higher-value addition.

## 5c. Lead-lag: THB and DXY move together, neither leads

- Daily: corr(THB_t, DXY_t) = 0.48; THB_t vs DXY_{t±1,2} ≈ 0. **No daily lead either direction.**
- Hourly (2024-12→2026-12, ~12k bars): same-bar corr = **0.479**; cross-correlations at ±1h/±2h/±3h/±6h all ≈ 0.
- Same-bar hourly corr is **stable across the regime break**: 0.478 pre-Aug-21 vs 0.498 post-Aug-21.

Interpretation: the daily-beta decay (0.78→0.34) is **not decoupling** — when DXY moves, THB still
follows hour-by-hour. The beta fell because THB accumulated large *idiosyncratic* daily moves
(Thailand-specific drift/outflows) that dilute the daily regression. Co-movement is intact; the
idiosyncratic share grew.

## 6. Feature gap found (carded)

The thb-leg feature set has **no Thai rates, no BOT policy rate, no Thai yield curve, no flow data** —
exactly the variables that explain the current leg. `news_sentiment_thb` coverage starts ~2026-12-05.
Candidate additions: BOT policy rate (BOT publishes XLSX), Thai 10y/2y (FRED has no THB yields —
need a source), SET foreign-flow data, and the `fedfunds − BOT` differential as a feature.

## Watch levels (updated)

- Upside: **34.26** (Dec-18 intraday high), 34.50 (KBANK/Nation consensus), **34.85** (Apr-2025 regime high = regime break).
- Downside: 33.94–33.95 (Dec-15/16 dip floor), **33.77** (Oct-28 pivot), 32.56 (Aug-24 intraday low), 30.90 (Jan-27 regime low).
- Catalysts: **BOT MPC Dec-23** (hold expected — a surprise hike would be baht-positive), US CPI/jobs
  prints, FOMC path (Fed currently hiking — each hike widens the gap ~mechanically).

## Method notes / caveats

- Zigzag pivots are ex-post (need ≥2% reversal to confirm); intraday extremes differ from daily-close pivots by up to 3 sessions.
- Driver deltas are leg-window totals, not a fitted attribution — collinearity (DXY vs US2y vs EM) means
  shares shouldn't be summed. The rate-gap story is corroborated by levels (Fed +51bp vs BOT flat), not just correlation.
- `msci_em`/`ftse` end 2026-12-11/14 — slightly stale for the last week of the leg.
- 15m intraday only covers 2026-10-11→12-18; 1h covers 2024-12→now.
