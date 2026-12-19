# Anomaly sweep — 12 pre-registered hypotheses vs all history data

**Date:** 2026-12-19 · **Card:** `lab-anomaly-sweep` (attempt 2, mn01)
**Pre-registration:** `research/anomaly_sweep.yml` — committed
**before** any scoring (commits `1f49be1`, `23c4dd4`); one caveat
correction (survivorship) also committed pre-scoring.
**Script:** `experiments/fdi-sector-impact/research/anomaly_sweep.py`
**Machine output:** `experiments/fdi-sector-impact/data/anomaly_sweep_summary.json`
(+ `anomaly_sweep_h11_events.csv`; gitignored lab data)

Tony's ask: *"we have lots of history data, what speculations haven't
we crossed? happy with system, probing for luck."* — one batch, all
hypotheses fixed ex-ante, same era-matched placebo machinery as
OPS-0077, all results reported including NULLs.

## Scorecard

| # | hypothesis | primary stat | n | p_placebo | era-stable? | verdict |
|---|-----------|--------------|---|-----------|-------------|---------|
| H1a | 5d reversal → next 5d | loser-decile exc +0.26%/5d; L−W spread **+0.85%**/5d | 436 rebs | **0.0025** | yes (+0.91/+0.78%) | **SURVIVES** |
| H1b | 21d reversal → next 21d | registered direction REFUTED — flips to momentum: winner−loser **+0.86%**/21d | 436 rebs | **0.0025** | yes (+1.16/+0.57%) | momentum survives, reversal dead at 21d |
| H2 | 52w-high nearness → next 21d | near-high decile exc **+1.69%**/21d; spread **+2.83%**/21d | 432 rebs | **0.0025** | yes (−3.7/−2.0% d1−d10) | **SURVIVES** (George-Hwang confirmed on SET) |
| H3 | turn-of-month [−1,+3td] | +0.44%/4d window; +11bp/day vs ~0 | 620 months | **0.001** | yes (+0.35/+0.54%/win) | **SURVIVES w/ caveat** — see below |
| H4 | day-of-week | F=17.1; Mon **−13.6bp**, Fri **+16.4bp** | 12,652d | **0.0005** | yes (F 11.0/8.9; Mon−/Fri+ both eras) | **SURVIVES** (timing signal, not standalone) |
| H5 | MAX/lottery 21d | spread −0.04%/21d | 436 rebs | 0.51 | no | **NULL** |
| H6 | post-crash drift (>15% dd from 6m hi) | fwd20 exc −0.72%; fwd60 exc −1.88% | 47 events | 0.61 / 0.72 (2-sided) | no | **NULL** — if anything negative drift, n.s. |
| H7 | index inclusion (light re-run) | SET50 adds −3.2% exc p0-20 vs plac +0.9%; SET100 adds −0.2% | 324+768 ev | ≥0.33 | — | **NULL/weak — confirms 2026-12-16 canonical verdict** |
| H8 | SET Apr-May + Oct seasonality | AprMay +0.03%/mo; Oct −0.22%/mo | 620 mo | 0.48 / 0.60 | no | **NULL** |
| H9 | SPX→SET lead-lag | corr 0.246 (slope 0.21), hit 57.4% | 3,145d | **0.0005** (|corr|) | yes (0.256/0.235) | real co-movement; weak tradable (prior verdict stands) |
| H10 | XAU monthly seasonality | **Jan +3.8%/mo diff** (t=3.3); Dec-Jan +2.2% | 186 mo | **0.0025** (Jan), 0.0095 (D-J) | yes (+4.3/+3.0% Jan) | **SURVIVES — it's January, not Dec-Jan** |
| H11 | USDTHB around BOT MPC | post21 exc +0.19%; pre21 exc −0.22% | 87 MPC | 0.0005 / 1.0 | **NO** (e1 −0.13/e2 +0.52%) | **NULL** — era-inconsistent, t n.s. |
| H12 | volume-spike next-day reversal | spike-day signed exc −0.016% | 192k obs | 1.0 | — | **NULL** |

p_placebo = (1 + #{placebo ≥ real})/(B+1), one-sided in the
hypothesized direction; B=400 (sorts/H12), B=2000 (calendar/FX/XAU),
B=20/event (H7). 0.0025 = minimum resolvable at B=400.
Bonferroni context (12 tests, α=0.0042): H1a, H1b, H2, H3, H4, H9,
H10-Jan all pass; H10 Dec-Jan composite (0.0095) does not.

## Survivors — what they'd mean

1. **H1a — 5-day short-term reversal (the strongest new find).**
   Monthly-sorted deciles on the 289-name PIT universe: stocks in the
   bottom decile of trailing-5d TR return beat the top decile by
   **+0.85% per 5-day window** vs SET, in BOTH eras (+0.91%/+0.78%),
   p=0.0025 vs permuted-signal placebo. Loser-leg alone +0.26%/5d
   excess. Consistent with Thailand retail overreaction + the daily
   reversal seen in H12's non-spike days (+6bp/day, t=24.7).
   *Caveats:* long-short decile spread has residual beta tilt
   (losers≈high-beta); ~30-name EW deciles include illiquid names;
   gross edge must survive ~0.7% RT turnover costs — at weekly
   overlapping implementation ≈ 18%/yr cost vs ~44%/yr gross
   (0.85%×52). **Next step: beta-adjust + liquidity-floor + net-of-cost
   backtest before any promotion talk.**
2. **H1b/H2 — momentum cluster (21d horizon).** The 21d reversal
   hypothesis is REFUTED — it flips to momentum: past-21d winners
   beat losers +0.86%/21d. Independently, George-Hwang nearness-to-
   52w-high gives near-high decile **+1.69%/21d excess vs SET**,
   spread +2.83%, era-consistent — the cleanest classical anomaly
   confirmation in the sweep. These two are the same phenomenon
   (12m-ish momentum on TH large/mid caps) measured two ways.
3. **H3 — turn-of-month index timing.** +0.44% per 4-day window on
   SET (t=3.5), +0.57% on SET50 (t=3.4), weak on MAI/SETHD; EW
   all-stock basket also +12bp/day → **broad, not mega-cap** (this
   REFINES yesterday's calendar-effects verdict, whose per-window
   p_beat=0.44 tested single windows not means, and whose SET50-member
   EW basket reversed — my all-PIT EW does not). Tradeable expression
   = index-level timing only (futures/ETF/unit trust), ~12 switches/yr.
4. **H4 — day-of-week.** Monday −13.6bp, Friday +16.4bp per day,
   F=17.1 p=0.0005, both eras. Classic calendar; not standalone
   tradeable (2 days/wk) but a real timing input for execution
   scheduling (avoid Monday opens, prefer Friday exposure).
5. **H10 — XAU January.** Jan mean +3.99%/mo vs +0.17% others
   (diff +3.81%, p=0.0025, 11/15 positive, era-consistent). The
   earlier "Dec-Jan" screen was really a **January** effect — Dec
   alone is NULL (+0.68%/mo, era-inconsistent). n=15 Januaries is
   thin; feeds the parked `seasonal` register idea.
6. **H9 — SPX→SET lead-lag re-confirmed.** corr 0.246 same-day pair
   (prior US session → next SET session, per the verified ICT
   convention), hit 57.4%, era-consistent, p=0.0005 vs circular-shift
   placebo. Lag controls show it's contemporaneous co-movement
   (SPX→SET+1 ≈ 0.02), matching the 2026-12-14 verdict: real but a
   few bp — risk-overlay input, not a standalone signal.

## Explicit NULL list (do not re-tread)

- **H5 MAX/lottery** — high-21d-max names do NOT underperform
  (spread −0.04%/21d, p=0.51). Distinct from the lowvol survivor.
- **H6 post-crash drift** — 47 drawdown episodes 1975-2025 (incl.
  1997, 2008, 2020 — note: 1973 impossible, SET launched 1975):
  fwd20 −0.72%, fwd60 −1.88% excess, both n.s. vs placebo. No
  oversold-rebound edge at index level.
- **H7 index inclusion** — light re-run consistent with canonical
  2026-12-16 study (WEAK, short-side only): SET50 adds give back
  −3.2%/21d post-effective vs placebo +0.9% (underperform, p≈0.33
  two-sided — direction right, power thin); SET100 flat.
- **H8 SET seasonality** — Apr-May (Songkran) +0.03%/mo and Oct
  −0.22%/mo, both n.s. and era-inconsistent. (Apr alone +0.90%/mo
  t=0.9 also n.s.)
- **H11 USDTHB-BOT cycle** — 87 MPC dates 2014-12→2026-10: post-21d
  +0.19% (p_t=0.33) but era-inconsistent (−0.13%/+0.52%) → NULL.
  Consistent with bot_rate_drift's equity-side NULL.
- **H12 volume-spike reversal** — 192k spike obs: −0.016% signed
  excess, p=1.0. Volume spikes carry no next-day reversal edge.
  (Aside: NON-spike days show +6bp/day sign-flip reversal t=24.7 —
  that's the H1a phenomenon at daily frequency, not spike-conditional.)

## Prior-art map (what was already known)

| hyp | prior coverage | relation |
|-----|---------------|----------|
| H1,H2,H5 | microstructure factor study (today: lowvol survivor, amihud NULL); factor_test momentum variants | NEW signals — reversal/52w/MAX not previously scored on PIT universe |
| H3,H4 | calendar_effects_scan 2026-12-18 (TOM NULL per-window; DOW not tested); regime_calendar_screen 2026-12-14 (dow4 hint) | H3 REFUTES the earlier NULL on mean-based placebo + all-stock EW; H4 new |
| H6,H8,H10,H12 | none found | NEW |
| H7 | set-index-reconstitution-2026-12-16 (canonical, WEAK) | confirms |
| H9 | global-indexes-2026-12-14 H-A (modest lead-lag) | reconfirms |
| H11 | bot_rate_drift 2026-12-18 (equity baskets NULL) | extends to USDTHB — still NULL |

## Caveats & method notes

- Universe: `set_pit_stocks_tr` 289 names, tr_close, **delisted
  names included** (verified — survivorship caveat in the original
  task text was wrong; corrected in the pre-registration pre-scoring).
- Cross-sectional stats are decile EW excess vs SET index over
  calendar-aligned windows (≥80% coverage required); placebo =
  permuted signal per rebalance (P1 convention from
  microstructure_factor_study).
- H3 placebo compares MEAN of random 4-consecutive-day windows —
  different (more appropriate for means) than the earlier study's
  per-window exceedance test; both reported.
- H9 uses the verified ICT convention (SPX bar D closes ~04:00-05:00
  ICT D+1 → pairs with SET D+1); era = 2014+ only (spx.csv span).
- H11 placebo margin relaxed to 17td (MPC spacing ~30-45td makes
  wider exclusion infeasible); disclosed in JSON.
- SET100 60d hole Oct-Dec 2005 handled by masking gap-spanning
  returns (only affects SET100-level tests; none of the 12 use
  SET100 index directly — H7 uses PIT stock prices).
- Survivorship: none on PIT tree; fdi `set_stocks/` (87 names) was
  NOT used for scoring (pulled for completeness only).

## Recommended next steps (for idea-register / cards)

1. **Promotion candidate:** H1a 5d-reversal + H2 52w-momentum →
   beta-adjusted, liquidity-floored, net-of-cost backtest
   (microstructure_factor_study engine conventions) before any
   ledger. Both are cross-sectional sorts on the same PIT universe —
   one combined "cross-sectional anomaly" study card.
2. **H3 TOM:** index-level timing study on SET/SET50 futures or
   ETF/unit-trust implementation; verify on SET50-only window
   2005+ vs full 1975+ for regime decay.
3. **H4 DOW:** fold into execution-timing layer (avoid Monday,
   prefer Friday) — cheap config, not a strategy.
4. **H10 Jan:** update parked `seasonal` idea — the effect is
   January-specific; n=15 argues for the scheduled deep re-test
   already parked for 2027-12.
