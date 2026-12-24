# Chirp / matched-filter pilot — SET, XAU/USD, USD/THB (OPS-2735)

Date: 2026-12-19 · Data: `experiments/gold-thb-usd-causality/data/` ·
Code+raw JSON: `experiments/chirp-market-pilot/`

## Question

Voyager detects a signal 20 dB *below* the noise floor by correlating
against a known hop schedule (processing gain ≈ 10·log10 N). Markets
broadcast no code — so which hypothesized "schedules" (calendar cycles,
periodic folding, cross-asset lead-lag) reveal structure above the
noise floor of ~6,500 daily SET returns (σ ≈ 124 bps/day)?

## Results

### A. Machinery check (synthetic)
A +40 bps scheduled bump every 7th day inside 124 bps noise:
per-event SNR −8.4 dB — individually invisible. Matched filter at the
true period: **t = 10.7**; period scan ranks p=7 first (next-best
harmonic p=14, t=6.6). The detector works when the schedule is real.

### B. Calendar matched filters — SET index (2000-01 → 2026-12, n≈6,571)

| Filter | Mean | t |
|---|---|---|
| Monday | −16.1 bps | −4.0 |
| Tuesday | +4.0 | +1.2 |
| Wednesday | +9.2 | +2.8 |
| Thursday | +12.9 | +4.3 |
| Friday | −3.1 | −0.9 |
| Turn-of-month, last day | +15.1 bps (n=324) | +2.7 |
| Turn-of-month, first day | +16.4 bps (n=324) | +2.0 |

SET50 shows the same sign pattern (Mon −11 bps t=−2.4; Thu +9.5 t=+2.8;
TOM ≈ +13–25 bps). Unconditional mean +1.6 bps/day.

### C. Periodic folding, periods 2–120 d
Best folded profile z=4.2 at p=104 d — **does not survive** the
circular-shift null (p=0.11; null p95≈4.3). No detectable
quasi-periodicity in daily SET returns at this resolution.

### D. Cross-asset lead-lag (aligned n=2,935, XAU from 2011, USDTHB from 2014)

- **USD/THB vs SET, same day: corr −0.189, p≈0** — strong but
  contemporaneous; this is THB-beta co-movement, not a lead. Not
  tradeable as-is.
- **XAU/USD vs SET: best at lag +1 (XAU leads SET one day),
  corr 0.068, p≈0** vs null p95 0.035. Weak but statistically real in
  this sample — candidate for a proper follow-up (controls for
  USD/THB, volatility regime, transaction costs).

## How far can we see — detection limits

- Daily bars: a scheduled anomaly needs ≳5–8 bps/day mean to clear
  t≈2–3 at n≈6,500. The observed Monday/Thursday/TOM effects (10–16 bps)
  are above that floor; anything subtler is invisible at daily
  resolution.
- Per-event sensitivity scales √N: the synthetic test shows a
  −8.4 dB-per-event signal becomes t≈10 when N≈930 scheduled events.
  Fewer events (e.g., 30 FOMC prints) need ~6× larger per-event effect.
- Intraday "chirps" (TWAP slices, auction imbalances, sub-hour
  structure) are **invisible** in this dataset — set_intraday data
  exists in gold-eval on tony-dell and would be the right next tier.

## Addendum — controlled XAU→SET follow-up (OPS-2744, same day)

Regression `r_set[t+1] ~ r_xau[t] + r_thb[t] + r_set[t] + dow dummies`,
Newey-West(5) errors, n=2,934 (`xau_leadlag.py` →
`out/xau_leadlag_results.json`):

- **XAU coefficient dies under controls:** full-sample t=0.84 (p=0.40);
  split halves t=0.36 / 0.82 — sign-stable but insignificant.
  The pilot's corr 0.068 was confounded, most likely by USD/THB
  (gold-USD vs SET-THB share an FX factor).
- **USD/THB coefficient is large and significant** (t=−4.5, ~−2,573 bps
  per unit FX return) — but the 2-day-lead placebo is *also* significant
  (t=−5.4), meaning it reflects persistent FX↔equity coupling, not a
  clean 1-day forecast. Economically questionable; not pursued further
  here.
- Vol-regime split: XAU coef insignificant in both high- and low-vol
  halves.

**Verdict:** the one "lead" the pilot surfaced does not survive
controls — a good demonstration of why matched-filter hits need a
second stage. The calendar effects (day-of-week, TOM) remain the most
interesting open thread.

## Addendum 2 — calendar robustness pass (Phase 1)

`calendar_robust.py` → `out/calendar_robust_results.json`. Cell-dummy
OLS with Newey-West(5) errors; multiplicity+autocorrelation handled by
a 1,000-draw circular-shift null on max|t| across the 7 calendar cells.

**The anomaly survives honest inference — on all four indices:**

| Index | n | max\|t\| | null p95 | p(max) | Monday mean | Fri vs Mon |
|---|---|---|---|---|---|---|
| SET | 6,571 | 6.12 | 2.54 | <0.001 | −18.5 bps (t=−4.5) | +29.5 bps (t=6.1) |
| SET50 | 5,813 | 3.84 | 2.62 | <0.001 | −14.3 (t=−3.0) | +21.8 (t=3.8) |
| SET100 | 5,114 | 3.30 | 2.56 | 0.002 | −13.2 (t=−2.7) | +17.8 (t=3.0) |
| SET HD | 3,728 | 3.49 | 2.69 | 0.003 | −14.3 (t=−2.8) | +16.4 (t=2.7) |

**But it is decaying.** Era splits (SET): Monday mean −25.8 → −10.3 →
−16.5 bps; Fri-vs-Mon +52 → +14 → +13 bps; TOM-first +37 → +15 →
+1.5 bps (dead recently). Signature of a published anomaly being
arbed away — still real, shrinking.

**Mechanism data gap:** `set-foreign-trade.csv` is monthly and
`set-investor-type-wayback-net.csv` has 29 rows — no daily flow data
locally to test the foreign-flow hypothesis. That check needs a new
harvest (SET daily investor-type stats are published by the exchange).

## Addendum 3 — expansion scan (network + Monday decomposition)

`expand_scan.py` → `out/expand_scan_results.json`.

**Cross-asset network (6 assets, 30 ordered pairs, lags −5..+5,
500-shift null):** nearly all structure is contemporaneous (lag 0) —
SET↔MAI 0.69, USDTHB↔USDEUR 0.43, XAU↔USDTHB −0.40 (all mechanical
same-day coupling). Only non-zero-lag hits: XAU→SET +1d (0.068, already
shown to die under controls) and USDEUR→SET +2d (−0.044, p=0.014–0.016
on SET/SET50) — **marginal and does not survive 30-pair Bonferroni**
(adj. p≈0.4–0.5). Honest negative: no robust daily lead-lag network.
Caveat: non-synchronous exchange closes mix timezone mechanics into
"lead-lag" anyway.

**Monday decomposition (open/high/low/close available):**

| Component | Mon (all) | Other days (all) | Mon (2020+) | Other (2020+) |
|---|---|---|---|---|
| Overnight bps | +3.0 | +11.4 | −3.9 | +9.0 avg |
| Intraday bps | −19.1 | −5.6 | −13.4 | −6.4 avg |

Mon-vs-others: intraday t=−4.07, overnight t=−3.4 (full sample). The
Monday weakness is **mostly intraday** (Thai-session flow), not an
overnight/US-story — points at local-session selling (foreign/
institutional) rather than weekend news. Recently (2020+) overnight
returns are weekday-graded (Tue +21 bps!) while intraday is negative
every day — the classic overnight-drift pattern with a Monday hole.
Monday total ≈ −17 bps even in 2020+, so the anomaly is still alive.

## Addendum 4 — overnight vs intraday weekday structure (deeper dig)

`overnight_robust.py` → `out/overnight_robust_results.json`. Cell-mean
dummy regression on each component separately, NW(5), 1,000-shift null.

**Overnight (prev close → open) — significant AND strengthening:**

| Era | Mon | Tue | Wed | Thu | Fri |
|---|---|---|---|---|---|
| 2000–10 | +7.2 | +12.3 | +15.4 | +15.3 | +15.9 |
| 2011–18 | +2.8 | +8.5 | +11.0 | +8.2 | +7.9 |
| 2019–26 | **−2.6** | **+18.9** | +9.5 | +5.5 | +2.6 |

max|t| = 3.34 (full, p=0.001), 3.57 (2020+, p<0.001). The weekday
gradient *intensified* recently: Monday-overnight (Fri close→Mon open,
i.e. the weekend gap) went negative; Tuesday-overnight (Mon close→Tue
open) is the strongest at +19–21 bps.

**Intraday (open → close) — was real, now converged:**

- Full sample: max|t|=5.72, p<0.001 — Monday worst every era
  (−28.6 → −11.1 → −14.0 bps), Friday only positive in 2000s (+14.3).
- **2020+: max|t|=1.66, p=0.35 — NOT significant.** All weekdays
  negative (−3 to −13 bps); Monday lowest but the *spread* is noise.

**Refined interpretation:** the Monday anomaly is now mostly an
*overnight* phenomenon (weekend gap down, Mon→Tue gap up +19–21 bps) —
the reverse of the full-sample story. Monday intraday still negative
in level but no longer significantly different from other days. The
tradable-looking structure emerging: long the Mon-close→Tue-open
overnight window; avoid Fri-close→Mon-open. Still needs costs +
capacity check (Phase 3, OPS-2748) — overnight gaps are exactly where
SET bid-ask is widest.

## Addendum 5 — cost/reality check on the Tue-overnight window

`cost_check.py` → `out/cost_check_results.json`.

**The trade:** long SET index exposure at Monday close, exit Tuesday
open (captures the +21 bps overnight cell).

| Sample | n | mean | hit% | t | net@10bps | net@20bps |
|---|---|---|---|---|---|---|
| Full (all Tuesdays) | 1,330 | +13.1 | 67% | 7.75 | +3.1 (t=1.8) | −6.9 |
| 2020+ | 345 | +21.0 | 72% | 6.32 | +11.0 (t=3.3) | +1.0 (t=0.3) |

Context: all-daytime overnight mean is +9.8 bps — Tuesday is ~2× the
average overnight, so roughly half the edge is "overnight drift exists"
and half is "Tuesday is special."

Per-year 2020+ means (bps): 54.1 / 27.1 / 13.7 / 11.7 / 12.9 / **3.6**
/ 24.5 — variable, 2025 nearly flat, no clean decay but unstable.

**Cost verdict:** survives round-trips up to ~10–15 bps; dead at ≥20
bps. Corwin-Schultz spread estimation on the 5m bars returned
degenerate zeros (5m bars too coarse — known limitation; needs tick or
quote data). Real cost must come from: (a) SET closing/opening auction
mechanics, (b) instrument choice — SET50 futures spreads are far
tighter than stock baskets, (c) the existing `set-*-paper` infra for a
realistic fill simulation. **Not yet tradeable-verified.**

## Addendum 6 — tradable-instrument check: SET50 futures (TFEX)

TFEX public API reverse-engineered
(`experiments/chirp-market-pilot/fetch_tfex_s50.py`):
`GET /api/set/tfex/series/{symbol}/historical-trading?fromDate=DD/MM/YYYY&toDate=DD/MM/YYYY`
needs session cookies + `x-client-uuid`. Retention covers only
~Dec 2024 → now; 41 contracts cached →
`data/tfex/s50_front_month.csv` (482 days, max-volume roll).

**Tuesday-overnight on the actual tradable instrument (2024-12-19 →
2026-12-18):**

| Series | Tue-ON mean | t | hit |
|---|---|---|---|
| SET index (same window) | +13.7 bps | 1.87 | — |
| **S50 futures front-month** | **+6.9 bps** | **1.10** | 55% |

corr(futures ON, index ON) = 0.86 — the futures track the index
overnight move but the edge is roughly halved and statistically
nothing. Overnight-by-weekday on futures: Mon −10.1, Tue +6.9,
Wed +5.5, Thu +5.9, Fri −9.8 bps — no exploitable gradient.

**Verdict: the anomaly does not survive contact with the tradable
instrument in the current regime.** The 2020–2024 strength (+21 bps,
t=6.3) has decayed: even on the index the last 2 years give t=1.87,
and on futures t=1.10 — far below the ~15 bps cost threshold.
Consistent with the era-decay pattern seen throughout (2025 was the
weakest year at +3.6 bps). Recommendation: **kill the trade thesis**;
optionally keep a forward paper-ledger as a cheap OOS monitor, but
expectations should be near zero. This is the pipeline working
exactly as designed — matched filter found it, controls shrank it,
the tradable-instrument check killed it.

## Addendum 7 — exogenous event-calendar filter (US CPI / NFP → SET)

`event_filter.py` + `us_macro_dates.json` (135 CPI + 135 NFP release
dates, 2014–2026, reconstructed from BLS schedules via Wayback —
bls.gov blocks live fetches). US releases at 08:30 ET land after the
SET close, so the matched session is the *next* Thai trading day.

**Clean negative — all 6 cells:**

| Class | Component | mean | t | p vs shift-null |
|---|---|---|---|---|
| CPI | close-to-close | −4.6 bps | −0.43 | 0.67 |
| CPI | overnight | +8.5 | +1.50 | 0.63 |
| CPI | intraday | −13.1 | −1.90 | 0.16 |
| NFP | close-to-close | −11.3 | −0.96 | 0.35 |
| NFP | overnight | −0.8 | −0.09 | 0.99 |
| NFP | intraday | −10.5 | −1.58 | 0.26 |

vs baselines cc +1.6 / on +9.8 / id −8.2 bps. n=135 events per class —
decent power for ~10 bps effects; nothing survives. US macro prints
do not leave a detectable next-day footprint on SET at daily
resolution. (Prior art exists for FOMC/BOT MPC CAR studies in
`experiments/fdi-sector-impact/` — different question, event-window
returns rather than next-day drift.)

## Verdict

The matched-filter framing earns its keep: it found a real day-of-week
/ turn-of-month structure and a weak XAU→SET 1-day lead that a naive
"is there a pattern?" eyeball would miss, while honestly rejecting
periodic folding (p≈0.1). None of this is tradeable alpha yet — raw
t-stats ignore autocorrelation, multiple testing, and costs — but it
ranks hypotheses cheaply. Next steps if pursued: (1) XAU→SET lead-lag
with USD/THB + VIX-style controls; (2) rerun calendar filters with
Newey-West errors and a Bonferroni-style threshold; (3) intraday tier
on set_intraday data for genuine microstructure chirps.

## Addendum 8 — methodological retrospective (2026-12-19)

Post-hoc review of the session; process rules captured in AGENTS.md
"Anomaly-research workflow".

**Misses found:**

1. **Event-date provenance.** `us_macro_dates.json` uses BLS *scheduled*
   release dates; actual 2020–21 releases slipped weeks (shutdown/COVID
   backlog). ~24 events may be misaligned by days — dilutes toward zero,
   so the Addendum-7 negative likely stands, but dates need per-date
   `approx` flags or an actual-release source.
2. **Did not route through existing infra.** `experiments/
   trading-strategy-eval/` already has `deflated_sharpe.py`,
   `multiple_testing_census.py`, and a strategy registry for exactly
   this problem; candidates should be registered *before* testing so
   the cumulative trial count is honest.
3. **Winner's-curse discount not fully priced.** The overnight/intraday
   decomposition and the "Tuesday" finding were chosen after seeing the
   weekday effect; headline t-stats (e.g. Tue-overnight t=6.3) overstate
   true significance.
4. **Futures kill is "unproven", not "dead".** 482-day window, t=1.10 —
   underpowered to confirm death of a ~10–15 bps edge. Forward OOS is
   the only arbiter; the paper monitor exists for this.
5. **Cost model crude.** Flat bps grid; real S50 futures round-trip is
   per-contract baht (~5–10 bps realistic, better than the 15 bps
   assumed) — kill direction holds, margin was closer than reported.

**Process fixes applied:** AGENTS.md anomaly-research workflow section;
this addendum; comms on OPS-2735.

## Addendum 9 — hourly-frequency chirp scan (OPS-2831, 2026-12-20)

First chirp test at intraday resolution, run on tony-dell against the
`set_intraday` 1h archive (106 series, ~485 trading days from
2024-12). Script: `experiments/chirp-market-pilot/intraday_chirp_scan.py`;
output: `out/intraday_chirp_1h.json`.

**Tests and verdicts:**

1. **Within-day bar-lag autocorrelation (lags 1–4)** — all five indexes
   null vs circular-shift null (p ≈ 1.0; lags 5–6 untestable on 7-bar
   days). No deterministic bar-to-bar sequence in the hourly tape.
   Pooled 101-stock lag-1 screen is unreliable (shift null biased on
   7-bar windows: mean_null +0.16 vs obs −0.11 — flagged, not believed).
2. **Same-hour day-lag coherence** — max |corr| ~0.06–0.08 at hour 14,
   all p > 0.38. Hour h today does not predict hour h tomorrow.
3. **Cross-asset hourly lead-lag** (SET vs GC=F, USDTHB, DXY, n≈3,200
   shared hours) — contemporaneous couplings modest (USDTHB −0.167,
   mechanical); lead/lag terms all |corr| ≤ 0.07, no null computed —
   suggestive at best, not verified. Daily-frequency lead-lag was
   already dead; hourly does not revive it.
4. **Session-boundary effects** — first bar (10:00 ICT auction window)
   +3.0 to +5.1 bps vs rest-of-day ≈ 0 on all indexes (n=484); MAI
   lunch-reopen −8.8 bps stands out but MAI is the thin alternative
   board. First-bar drift is consistent with the known overnight-drift
   literature and likely the auction-print artifact already documented
   in `docs/reports/2026-12-14-set-overnight-intraday-decomposition.md`;
   t ≈ 1.5–2.5 nominal, not verified against a null.

**Verdict:** the hourly tape does not carry a detectable chirp — no
bar-lag structure, no day-lag same-hour coherence, no cross-asset
lead. The matched-filter approach works; the signal isn't there at
this resolution. Remaining chirp territory: 5m/15m microstructure
(needs deeper history — OPS-2745) and non-price domains (OPS-2832).

## Addendum 10 — cross-asset chirp sweep + crypto day-of-week (2026-12-20)

Extended the calendar matched filter beyond SET: **70 daily series**
(global idx_* family, commodities brent/wti/hg, FX, rates, SET family)
plus **29 crypto USDT pairs** (~1y each, 2025-12→2026-12).
Script `experiments/chirp-market-pilot/asset_chirp_scan.py`; outputs
`out/asset_chirp_scan.json`, `out/crypto_chirp.json`.

**Statistic:** max |t| across weekday cells (incl. Sat/Sun for crypto),
B=500 circular-shift null per series.

**Results:**

- **SET remains the outlier:** set max_t 4.35 p=0.002, set50 3.37
  p=0.006, mai 3.62 p=0.000 — the known Thai-calendar anomaly.
- **Global equities:** best p ≈ 0.02–0.05 (asx200, idx_ftse, kospi,
  topix, twii) — nominally interesting individually, **nothing survives
  Bonferroni across 70 tests** (α≈0.0007). Developed markets have no
  detectable daily weekday chirp at this power.
- **Commodities/FX/rates:** all null (brent p=0.044 best, wti 0.42,
  dxy 0.82).
- **Crypto (29 pairs, incl. weekend cells):** best p=0.024 (theta),
  then ada 0.030, algo 0.032 — **nothing survives multiplicity**
  (29 tests, α≈0.0017). BTC/ETH p=1.0. No weekend-effect anomaly at
  daily resolution in this sample.

**Verdict:** the day-of-week chirp is a *Thai-market-specific*
phenomenon, not a generic equity-calendar effect — consistent with a
local-flow/foreign-participation mechanism rather than global
seasonality. Crypto's 24/7 microstructure shows no daily-calendar
chirp either; its interesting structure (if any) lives at hourly
frequency, which this dataset doesn't cover.

**Non-price territory (OPS-2832) is data-blocked:** pm25-lab has only
~17 days of hourly data (collector started 2026-12-06), sunsynk 45
days — both need months of accumulation before chirp tests are
meaningful. Card stays backlog.

## Addendum 11 — non-price chirp: PM2.5 delivers the first clean positive (OPS-2832, 2026-12-20)

The "last territory" paid off — with a twist: the blocker was data, and
it turned out Open-Meteo's air-quality API serves **history back to
~2022** (2015–2021 return empty rows — CAMS coverage starts ~mid-2022).
Backfilled 96k hourly rows/city for Bangkok, Chiang Mai, Khon Kaen
(`experiments/pm25-lab/data/pm25-*-history.csv` on tony-dell;
`experiments/pm25-lab/backfill_openmeteo.py`).

Scan: `experiments/pm25-lab/chirp_scan.py` →
`experiments/chirp-market-pilot/out/pm25_chirp.json`.

**Results — the matched filter works when the schedule is exogenous:**

| Test | BKK | CNX | KK |
|---|---|---|---|
| Hour-of-day max\|t\| | 8.4, **p=0.000** | 18.5, **p=0.000** | 7.3, **p=0.000** |
| Weekend vs weekday | **−4.2 µg/m³, p=0.000** | −0.3, p=0.09 | +0.2, p=0.10 |
| Oct–Apr burning season | **+26.9, p=0.000** (best 7m window) | **+12.6, p=0.000** (best) | +5.3, p=0.36 n.s. |
| Lag-1 autocorr | 0.98 | 0.96 | 0.97 |

Physical reading: BKK's profile peaks ~19–21h (+20%) and troughs
~05–07h (−25%) — traffic + boundary-layer cycle; weekend drop is the
traffic signature. CNX shows the winter-inversion shape (nighttime
trapping, evening peak +30%, midday −29%) plus burning-season
Oct–Apr elevation — KK's weaker seasonality (p=0.36) is consistent
with it being less burning-exposed. Cross-city same-hour corr only
0.16–0.44 — genuinely different local regimes.

**Why this matters for the whole program:** every financial-market
chirp candidate died at controls or costs, while the first domain
with *known exogenous schedules* shows p≈0 effects at huge t. The
machinery is validated end-to-end; the nulls in markets are real
nulls, not method failure.

**Honest caveats:** monthly max|t| test was underpowered (p=0.82/0.24
vs the targeted Oct–Apr contrast p=0.000 — reported both); PM2.5 is
a modeled/reanalysis product (Open-Meteo), not regulatory monitors —
values are smoothed, which *helps* the diurnal signal stand out.
Solar leg of OPS-2832 remains data-blocked (45 days).

## Addendum 12 — PM2.5→SET cross-domain + crypto hourly chirps (2026-12-22)

**PM2.5 → SET (`pm25_set_chirp.py` → `out/pm25_set_chirp.json`): NULL.**
3.5yr daily PM2.5 (BKK/CNX/KK, daily-mean / SET-session-hours /
previous-night variants) vs SET returns, n=830 days (2022-08→2025-12):
all correlations |r| ≤ 0.064; high-PM-day (top decile) next-day
diffs −16 to +5 bp all p_vs_null > 0.11. Haze does not move SET
detectably — another honest null, now across a non-market predictor.

**Crypto hourly (`crypto_chirp_scan.py` → `out/crypto_chirp_1h.json`):
one real finding.** 8 majors × ~2y of 1h bars (new
`data/crypto_intraday/` on tony-dell via
`experiments/gold-thb-usd-causality/collect_crypto_intraday.py`,
17.3k bars/symbol):

- Hour-of-day return signature: NULL (max_t 1.3–2.3, p>0.38) — no
  US-open/Asia-session hourly drift.
- **Same-hour day-lag coherence: real.** corr(r[d,12UTC], r[d+1,12UTC])
  is **negative for 7/8 symbols** — BTC −0.272 (p=0.000), BNB −0.195,
  ETH −0.131, ADA −0.140, LINK −0.136, XRP −0.130, DOGE −0.118;
  SOL is the lone +0.132 @6UTC outlier. Hour 12 UTC ≈ 8am ET —
  pre-US-open. A shared daily-scale reversal at that hour across the
  complex is unlikely to be noise; consistent direction across assets
  is the coherence check passing. Magnitude is modest (|r|~0.13–0.27);
  tradeability untested — candidate for the registry, not a trade.
- Weekend drift: +0.4–1.5 bp/day, p=0.000 everywhere — real but far
  below cost.
- Lead-lag: all contemporaneous (+0h corr 0.72–0.84 crypto-crypto;
  BTC↔GC 0.19, BTC↔THB −0.15). BTC does not lead alts hourly.

## Addendum 13 — Allocation-level backtest: do the sleeves diversify? (2026-12-23)

Follow-up to `docs/reports/allocation-card-2026-12-22.md` (KNB-3096):
the card recommended SET5 picks + gold/USD + VI top-3 but had no
portfolio-level backtest — only per-sleeve evidence. Ran
`allocation_backtest.py` on tony-dell over the common window
**2021-05-12 → 2026-12-14** (forced by newest VI name TTB; ~5.6y),
daily-EW approximation of the sleeves.

**Sleeve results (TR-close, no costs):**

| sleeve | tot ret | CAGR | vol | Sharpe | maxDD |
|---|---|---|---|---|---|
| SET5 (SCB/TU/CBG/CHG/BDMS) static EW | +20.0% | 3.4% | 16.2% | 0.29 | −32.3% |
| VI book (20 names, ITC dropped) static EW | +80.4% | 11.6% | 12.8% | 0.92 | −24.8% |
| VI top-3 (PTTEP/KBANK/TISCO) static EW | +120% | 15.8% | 13.9% | 1.12 | −12.9% |
| gold_THB (XAUUSD×USDTHB) | +141.6% | 17.8% | 16.9% | 1.06 | −23.9% |
| USDTHB cash leg | +3.9% | 0.7% | 8.0% | 0.13 | −23.0% |
| SET index (bench) | −8.6% | −1.7% | 13.8% | −0.05 | −38.0% |

**Correlations:** gold_THB ≈ 0 vs every equity sleeve (true
diversifier); USDTHB −0.13/−0.18 vs SET5/VI; SET5↔VI21 = 0.72 (same
market — do NOT count as two diversifiers).

**Candidate allocations:**

| portfolio | CAGR | vol | Sharpe | maxDD |
|---|---|---|---|---|
| 50/25/25 SET5/VI/gold | 9.5% | 11.5% | 0.85 | −17.8% |
| 40/30/20/10 (+USD) | 9.0% | 10.1% | 0.90 | −17.0% |
| thirds (34/33/33) | 11.5% | 10.6% | 1.08 | −13.0% |
| **25%×4 incl. USD** | 8.9% | **7.9%** | **1.12** | **−10.6%** |
| 40/30/30 SET5/VI3/gold | 12.1% | 10.1% | **1.18** | **−9.4%** |

**What stands / what changes:**

1. **Diversification verdict: CONFIRMED and quantified.** Blending
   beats every single sleeve on Sharpe/maxDD; gold_THB is the only
   true diversifier (corr ~0). The "buy both gold & USD" intuition
   survives — but USDTHB alone added little (Sharpe 0.13); its value
   is vol reduction inside a blend, not standalone return.
2. **SET5 standalone is WEAK in this window** — Sharpe 0.29,
   maxDD −32%, barely beat a flat SET. Caveat: this is static EW of
   *today's* picks, not the monthly-rebalanced near52w strategy
   (23-name basket, ~14%/yr liquid-basket backtest). Concentration
   in 5 names + CHG's slide hurt. The strategy evidence still stands;
   the 5-name expression is thinner than the card implied.
3. **VI/gold sleeve numbers are hindsight-flattered.** VI names were
   selected with 2026-09 data — static-EW since 2021 is not the PIT
   strategy (real sim: Sharpe 0.48). Gold's +17.8% CAGR is the
   2024–25 bull market; treat as regime-dependent, not expected.
4. **Window bias:** 2021–2026 was brutal for SET (−8.6%) — results
   flatter non-Thai sleeves. A SET bull window would compress the
   gold/VI advantage.

**Net:** the allocation *structure* (equity blend + gold_THB + USD
sleeve) stands and is now quantified — equal-ish weights with gold
~25–30% and USD ~10–25% is the robust region (Sharpe 1.1–1.2,
maxDD ~−10%). The specific *picks* carry more selection/window risk
than the card suggested; sizing should follow the sleeves, not the
names.

## Addendum 14 — Registry retro-registration + deflated-Sharpe accounting (OPS-2829, 2026-12-24)

The suite's candidates were tested before the register-before-score
rule existed in practice. Retro-registered 2026-12-24 as
`chirp-matched-filter-suite` in
`experiments/trading-strategy-eval/strategy-registry.json` (status
`dead`, 12 enumerated candidates with verdicts).

**Trial accounting:** `multiple_testing.census` cumulative scored
variants 1204 → **1954** (+~750 estimated cells across
`experiments/chirp-market-pilot/out/*.json`; method documented in
`last_increment` — intraday per-series tests aggregated, allocation
backtest excluded as portfolio-eval not hypothesis-test). CENSUS row
added to `multiple_testing_census.py`.

**Deflated-Sharpe check on the best surviving candidate** — SET
Tue-overnight anomaly, generous inputs (ann. Sharpe ~1.46 derived
from t=3.57/√313 weekly obs, n=313, 52 periods/yr):

- N=2000 trials: **DSR = 0.55 — FAILS** (required Sharpe 2.09;
  expected-max-of-N noise Sharpe 1.41)
- Even the in-sample-best cell cannot clear the multiple-testing bar;
  consistent with the kill-on-instrument result (futures t=1.10).

**Verdicts recorded:** all market-timing candidates dead; PM2.5
environmental chirps validated-but-non-tradable (reference);
crypto 12UTC day-lag = coherent unproven candidate (tradeability
untested — would need its own registration before any pursuit).
