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
