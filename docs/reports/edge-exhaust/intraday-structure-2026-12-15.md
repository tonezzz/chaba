# Intraday structure screen — seasonality, vol signature, ON/ID split (2026-12-15)

Card `signal-geom-intraday` (OPS-2579), program
edge-exhaust-signal-geometry. Three structural questions on the
`set_intraday` archive (1h ~2y / 15m ~2mo / 5m ~1mo, 106 series =
5 indexes + TDEX + 101 stocks) plus gold legs (GC=F, USDTHB →
goldTHB): does the hour-of-day carry return/vol information, is the
realized-vol-vs-frequency signature diffusive, and does the SET
overnight anomaly extend to the stock cross-section and to goldTHB?

Reproduce:

```bash
python3 experiments/trading-strategy-eval/intraday_structure.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust
```

Companions: `intraday-structure-2026-12-15.json` (full stats) and
`intraday-structure-2026-12-15-hours.csv` (hour × series grid).
Script: `experiments/trading-strategy-eval/intraday_structure.py`
(reuses `clustered_edge.py` day-collapsed stats).

Prior art this extends (not duplicates):
`docs/reports/trading-strategy-eval/session-intraday-baseline.md`
(session-window hypotheses, 2026-12-14) and
`docs/reports/2026-12-14-set-overnight-intraday-decomposition.md`
(index-level ON/ID split, 25y daily + 1h cross-check). This card adds
per-hour resolution, the stock cross-section, the vol signature, and
the gold legs.

## Data notes

- 1h bars are ICT period-start labels; a trading day = bars at ICT
  10:00–16:00 (7 bars) + rare 16:30 auction prints (excluded from
  hour stats, kept in day close). Window 2024-12-16 → 2026-12-15,
  ~480 trading days.
- **Staleness**: median stock has 42% exactly-flat hourly bars
  (no trades → carried price). Per hour: 24% flat at 10:00 rising
  to 63% at 13:00 (lunch). All stock stats report `zero_frac` and
  `ex0` (nonzero-only) variants; L20/indexes are ~0% flat.
- L20 proxy = equal-weight mean bar return of the top-20 stocks by
  median daily turnover (close×volume): delta, kbank, advanc, ptt,
  gulf, ktb, scb, cpall, pttep, bbl, aot, true, bdms, scc, pttgc,
  bh, top, ttb, mint, cpf — turnover 2.7B–1.7B THB/day vs ~46M
  median for the neglect tier.
- goldTHB = GC=F × USDTHB inner-joined on hourly bars (432 SET days);
  GC=F is the XAU proxy, thb_x the USD/THB leg (~34).

## 1. Intraday seasonality — the first hour is reliably negative

Bar open→close returns by ICT hour. `edge`/`t` = clustered_edge
(day-collapsed vs the day's all-hours baseline, NW lag 5); `ex0` =
nonzero-bar mean. SET-family indexes agree almost exactly; the stock
cross-section confirms it (sym median column = per-symbol mean by
hour, % = fraction of 101 stocks positive).

| ICT hr | window | SET-family idx* mean bp | SET-L20 mean bp (t) | stocks pooled mean/ex0 bp (t) | sym median bp (%pos) |
|---|---|---|---|---|---|
| 10 | 10:00–11:00 open+auction | **−5.9** | **−4.0 (−2.0)** | **−6.5 / −8.5 (−2.9)** | **−6.5 (14%)** |
| 11 | 11:00–12:00 | **+2.7** | **+2.8 (+2.5)** | +2.7 / +4.4 (+2.2) | +2.9 (79%) |
| 12 | 12:00–13:00 | −1.1 | −1.4 (−1.6) | −1.3 / −2.5 (−1.2) | −1.2 (29%) |
| 13 | 13:00–14:00 lunch/pre-open | −0.9 | −0.7 (−0.8) | +0.9 / +2.6 (+1.8) | +0.7 (56%) |
| 14 | 14:00–15:00 reopen | **+1.4** | **+2.9 (+2.2)** | +2.5 / +4.0 (+1.9) | +2.3 (78%) |
| 15 | 15:00–16:00 | −1.2 | −0.8 (−0.6) | −0.4 / −0.8 (−0.1) | −0.6 (47%) |
| 16 | 16:00–close | +0.1 | +0.4 (+0.9) | −0.4 / −0.6 (+0.1) | −0.02 (50%) |

\* mean of SET/SET50/SET100/TDEX index stats; per-index clustered
t at h10 ranges −2.1…−3.0, at h11 +2.5…+3.0 (see JSON/hours CSV;
MAI excluded — it breaks the pattern, see below).

**Reading:**

- **Hour 10 is negative everywhere**: −4.0…−6.5bp mean across
  SET-family indexes, L20 and pooled stocks, clustered t ≈ −2 to
  −3, and only 14% of stocks have a positive mean first hour. Economically: the open auction (~09:55–10:00) prices in
  overnight sentiment, then the first continuous hour gives part of
  it back — same direction as the documented overnight→intraday
  reversal, resolved to hourly resolution.
- **Hour 11 rebounds** (+2.3…+2.9bp, t ≈ +2.5): first-hour weakness
  partially mean-reverts before lunch.
- **Hour 14 is the second positive cell** (+1.3…+2.9bp): the
  ~14:30 afternoon reopen hour carries the same sign as the
  session-baseline CAND-1 pm-momentum finding — consistent picture,
  different cut.
- **Vol has the classic U-shape**: pooled std 136bp at h10 → 42bp at
  h13 (lunch) → 85bp at h14 → 64bp at h16 (L20: 47→12→33→19bp).
  Open and reopen hours dominate variance; midday is dead.
- **Honest economics**: the h10 short / h11 long spread is ~8–11bp
  gross peak-to-peak vs ~30bp retail round-trip — statistically
  real, sub-cost as a standalone trade (same verdict class as the
  baseline's jump-continuation). Value is as a *conditioning*
  variable (e.g., fade-the-open filters, entry timing for the
  breadth-momentum candidate) and as a data-quality flag.
- MAI breaks the pattern (h10 ≈ 0, h13 +2.4 t=+2.8 instead) —
  small-cap board has different microstructure; don't generalize
  the SET result to MAI.

**Gold legs — no equivalent seasonality.** GC=F per UTC hour: all
means within ±4bp, no hour clears noise (largest |mean| 4.0bp at
UTC15, the US-data window, t not computed — sub-cost regardless).
goldTHB per ICT hour: same, nothing beyond ±4.6bp with low-n hours
(ICT4/5) where USDTHB fixing gaps break the join. Gold's hourly
means are flat; its information is in vol clustering (std 18–45bp
by hour, peaking UTC13–15 = US macro window), not directional drift.

## 2. Volatility signature — stocks sub-diffusive, gold diffusive

Per-period return stdev vs sampling interval, log-log OLS slope,
non-overlapping returns inside continuous runs only (session gaps
and lunch break excluded → no overnight contamination). 5m window
(~1 month, freqs 5m→4h) is the primary; 15m window (~2 months) is
the stability check. Slope ≈0.5 = Brownian; <0.5 = microstructure
noise/bid-ask bounce or staleness flattening fine returns; >0.5 =
vol clustering / trending inflating coarse intervals.

| group | n | slope median [IQR] (5m win) | slope median (15m win) |
|---|---|---|---|
| SET stocks | 101 | **0.37 [0.29, 0.45]** | 0.35 [0.29, 0.42] |
| SET/SET50/SET100 indexes | 3 | 0.57 [0.55, 0.57] | 0.55 [0.54, 0.55] |
| MAI / TDEX | 2 | 0.45 / 0.60 | 0.43 / 0.52 |
| GC=F (gold USD) | 1 | **0.507** (r²=1.00) | — |
| USDTHB | 1 | — | 0.42 (r²=0.99) |
| goldTHB (15m join) | 1 | — | 0.53 (r²=1.00) |

**Reading:**

- **Stocks sit well below 0.5 and it's stable across windows** —
  part genuine microstructure (bid-ask bounce, discrete ticks on
  ~0.01–0.05 THB prices) and part mechanical: the 42% flat-bar
  staleness suppresses fine-scale σ directly. Both effects push the
  same direction, so don't over-interpret the magnitude; the *sign*
  (sub-diffusive) is robust.
- **Indexes sit above 0.5** — expected for computed series: no
  microstructure noise, and intraday vol clustering (U-shape)
  makes coarse intervals capture relatively more variance.
  Confirms the signature is measuring real market structure, not a
  pipeline artifact.
- **GC=F is a textbook diffusion** (0.507, r²≈1): deep, continuous
  trading — the signature behaves exactly as theory says when
  microstructure is negligible. This is the cleanest validation
  that the method works.
- **goldTHB 0.53 ≈ diffusive** — the THB leg's mild sub-diffusivity
  (0.42, fixing/staleness in the FX print) is diluted by gold's
  clean signature. USDTHB alone is the noisiest leg.
- Practical use: the signature doubles as a **data-quality
  monitor** — a liquid name drifting toward 0.5+ would indicate
  improving price discovery (or a collector change); a sudden drop
  flags staleness. Worth re-running monthly as the 5m archive grows.

## 3. Overnight gap vs intraday drift — anomaly confirmed to stocks, weak in goldTHB

Day split on 1h bars (SET calendar): `on` = open(10:00 ICT bar)/
prev close(16:00 ICT bar) − 1; `oc` = close/open − 1 within the
session. t = Newey-West(5) on daily means. Extends the 2026-12-14
index study to all stocks and to goldTHB.

**Indexes (480d, matches prior report):**

| index | on bp/d (hit, t) | oc bp/d (hit, t) | cum on / oc |
|---|---|---|---|
| SET | +9.9 (0.61, +3.0) | −9.0 (0.42, −2.8) | +59% / −36% |
| SET50 | +8.9 (0.60, +2.5) | −6.9 (0.42, −2.2) | +51% / −29% |
| SET100 | +9.7 (0.60, +2.8) | −7.7 (0.41, −2.4) | +57% / −32% |
| MAI | +5.2 (0.59, +1.9) | −13.8 (0.44, −3.4) | +27% / −49% |
| TDEX | +7.5 (0.54, +2.5) | −5.2 (0.42, −1.6) | +41% / −23% |

**Stocks (n=100 with ≥100d):** median on **+10.3bp/d** vs median oc
**−6.9bp/d**; 82% of stocks have on>oc; 87% have positive mean
overning; only 23% have positive mean intraday. Market aggregate:
on +10.4bp/d (t=+3.3, hit 0.63), oc −8.5bp/d (t=−2.1). Split-half:
H1 oc −15.9bp/d → H2 oc −1.1bp/d — the intraday negative drift
**decayed ~93% in the second year**, same direction as the prior
report's "edge decayed through 2025–2026" note. Overnight stayed
positive both halves (+9.5 → +11.4bp/d).

**Gold:**

| series | window | days | on bp/d (hit, t) | oc bp/d (hit, t) | cum on / oc |
|---|---|---|---|---|---|
| goldTHB | SET-aligned (10:00→~17:00 ICT) | 432 | +7.3 (0.55, +1.2) | +1.4 (0.57, +0.4) | +32% / +5% |
| GC=F | UTC days | 615 | +1.8 (0.46, +1.5) | +4.6 (0.52, +0.8) | +11% / +25% |
| USDTHB | UTC days | 582 | +2.6 (0.33, **+5.4**) | −2.3 (0.48, −1.4) | +16% / −13% |

- **goldTHB shows a mild overnight tilt that is NOT significant**
  (t=1.2) and decayed (H1 +15.7 → H2 −1.1bp/d). Gold does not share
  the SET anomaly — its returns are not concentrated in the
  Thai-closed window; if anything GC=F's weak positive intraday
  drift (+4.6bp/d n.s.) offsets.
- **USDTHB alone has a real overnight-drift signature** (t=5.4):
  the baht tends to weaken while Bangkok sleeps (on +2.6bp/d ≈
  USDTHB gaps up) and retrace intraday (−2.3bp/d). Hit rate 0.33
  with positive mean = rare-but-large up-gaps. Consistent with
  offshore/foreign-flow timing, and with the causality screen's
  finding that global assets *lead* Thai assets by a day — the
  THB leg looks like the transmission channel. Still ~5bp/day gross
  vs THB trading costs; context not candidate.
- Boundary caveat on goldTHB: close proxy = 09:00 UTC bar ≈17:00
  ICT, ~20min past the SET close; open = 03:00 UTC bar ≈10:00 ICT.
  ±20min slop doesn't move daily stats.

## Verdicts

| question | verdict |
|---|---|
| Intraday seasonality in SET? | **YES — structural**: h10 reliably negative (t≈−2…−3 across indexes AND pooled stocks, 14% positive), h11 + h14 positive; vol U-shaped. Real but sub-cost standalone (~8–11bp gross spread vs 30bp RT). Use as conditioning/filter, not signal. |
| Gold session effects? | **NO directional seasonality** — hourly means flat ±4bp; only vol clustering by session (US-data hours). |
| Vol signature sane? | **YES**: GC=F slope 0.507 textbook-diffusive validates method; stocks 0.35–0.37 sub-diffusive (microstructure + 42% staleness); indexes 0.55–0.60 super-diffusive (clustering, no microstructure). Doubles as data-quality monitor. |
| ON/ID anomaly extends to stocks? | **YES**: 82% of stocks on>oc; market on +10.4bp/d t=3.3 vs oc −8.5 t=−2.1; intraday decay H1→H2 (−15.9→−1.1) mirrors index-level decay. |
| goldTHB shares the anomaly? | **WEAK/NO**: +7.3bp/d overnight tilt n.s. (t=1.2), decayed to ~0 in H2. USDTHB leg alone has the stronger ON signature (t=5.4) — THB-weakness-overnight is the cleaner statement. |

## Caveats

- **Staleness**: 42% median flat hourly bars in stocks — means are
  diluted toward zero; `ex0` columns give traded-bar-only means
  (h10 −8.5bp vs −6.5bp pooled). Zero bars also mechanically push
  vol-signature slopes down; treat stock slopes as lower bounds on
  "true" microstructure noise.
- **Survivorship**: stock universe = current SET100 PIT members +
  JTS; no delisted names (same caveat as baseline).
- **L20 turnover** computed from the same 1h bars (close×volume,
  median over days ≥60 obs); not free-float-adjusted.
- **goldTHB** = GC=F futures × USDTHB spot-ish print, hourly;
  basis/roll noise ignored. SET-aligned windows carry ±20min
  boundary slop.
- **Multiple comparisons**: 7 hours × 8 series ≈ 56 cells; the h10
  result survives because it replicates across 5 indexes + pooled
  cross-section + per-symbol median (14% positive) — three
  independent cuts agree. Other cells are context.
- 15m/5m windows are ~1–2 months — vol-signature levels are
  window-dependent (verified direction-stable 5m vs 15m, not
  level-stable); slopes should be re-estimated as history grows.

## What this changes for the program

1. **Entry timing matters more than direction**: the first hour
   systematically gives back ~5–8bp — any intraday entry rule
   (e.g., the CAND-1 pm-momentum tilt) should treat h10 weakness
   as *expected*, not signal; conversely h11/h14 are the
   statistically friendlier windows.
2. **The overnight anomaly is a stock-level fact, not just index
   composition** — 82% breadth is about as unanimous as factor
   structure gets. Its H2 decay (−15.9→−1.1bp/d intraday) says the
   *intraday* leg is closing; the overnight leg persists.
3. **goldTHB is not a SET-anomaly vehicle** — the gold/THB edge
   documented elsewhere is not explained by Thai-hours return
   concentration; it lives in the daily/overnight-info channel
   (causality screen) instead.
4. **Vol signature = cheap data-quality canary** — rerun monthly;
   slopes drifting toward 0.5 on stocks would mean the collector's
   staleness problem is healing (or prices are getting noisier).
