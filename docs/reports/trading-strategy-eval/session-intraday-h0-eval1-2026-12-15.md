# Session/Intraday God — eval1 scorecard (H0 candidate setups)

2026-12-15 · card `god-session-intraday-h0-eval1` · program
`trading-strategy-evaluation-program` · script
`experiments/trading-strategy-eval/session_intraday_eval1.py` ·
machine output `session-intraday-h0-eval1-2026-12-15.json`.

**Discovery pass on the four canonical H0 setups.** Pre-registered
BEFORE scoring in `strategy-registry.json → strategies["session-intraday"]`
(commit `2b0c13a`, trials 1083 → 1106 = +23 scored variants). This is
not a promotion pass — the ~2027-01-25 forward re-run on newly
accumulated bars is the OOS arbiter.

## Data

`set_intraday` archive copied read-only from the tony-dell exec
checkout (gitignored runtime data): **49,996 symbol-days, 106
symbols** (^SET/^SET50/^SET100/^MAI/TDEX + ~101 current SET100-PIT
stocks + JTS), **2024-12-16 → 2026-12-15** (~483 trading days).

| interval | depth | use |
|---|---|---|
| 1h | ~2y / ~483d | **primary** — all four candidates |
| 15m | ~40d (from 2026-10-19) | sensitivity only: orb15, gap15-fade (idx tier) |
| 5m | ~20d | skipped — too thin for any verdict |

Universe tiers: `idx` = 5 indexes (headline), `liq` = top-20 stocks
by median daily turnover (ADVANC, AOT, BBL, BDMS, BH, CPALL, CPF,
DELTA, GULF, KBANK, KTB, MINT, PTT, PTTEP, PTTGC, SCB, SCC, TOP,
TRUE, TTB), `all` = ~75 stocks with ≥120 days (**survivorship-
flagged**: current SET100 constituents, no delisted names).

## Pre-registered rules (frozen)

Session model = baseline-verified ICT windows (10:00 open, 12:30
session-I end, ~14:30 afternoon open via open-of-14:00-bar proxy,
~16:30 close). Costs = **0.15%/side ≈ 30bp RT flat** (registry
convention; no bid/ask in bars — conservative flat-spread
assumption; gross + breakeven-RT reported per variant). Stats =
per-symbol-day pnl → day-level collapse (cross-sectional mean per
date) → t/hit over days; split-half IS/OOS sign check;
`clustered_edge.daily_collapsed_edge` vs same-window baseline
(nw_lag=4); daily equal-weight mean-net equity → Sharpe/maxDD.

| # | variant | rule |
|---|---|---|
| 1 | `orb1h` | OR = 10:00-bar hi/lo; first close beyond among 11/12/14/15/16 bars → enter at that close, exit day close |
| 2 | `fh1-cont` | sign(first1h_ret) from close(10:00)→day_close |
| 3 | `fh1-rev` | opposite sign, same window |
| 4 | `gap-fade` | −sign(lunch_gap)·pm_ret, pm_open→day_close |
| 5 | `gap-cont` | +sign(lunch_gap)·pm_ret |
| 6 | `auc-mom` | sign(last1h)·auc_ret, close(16:00)→day_close — needs a ≥16:30 auction print |
| 7 | `close-trend` | sign(pm_open→close15)·(day_close/open16−1) |

`fh1-rev`/`gap-cont` are the mirror images of 3/4 (kept as separate
registered variants — they are distinct scored parameterizations).
First-hour **fade** was NOT re-run: settled evidence
(`edge-exhaust/intraday-structure-2026-12-15.md` — real but
sub-cost); `fh1-cont` is the untested opposite sign.

## Verdicts

| candidate | idx gross bp (t_day) | liq gross bp (t_day) | all gross bp (t_day) | net-of-30bp verdict |
|---|---|---|---|---|
| orb1h | +2.6 (−0.5) | **−7.8 (−7.0)** | **−8.2 (−8.3)** | **REJECT** — ~0 on idx, significantly *negative* gross on stocks |
| fh1-cont | +2.0 (+0.8) | −1.1 (−0.7) | +0.3 (+0.04) | **REJECT** — no edge in either direction |
| fh1-rev | −2.0 (−0.8) | +1.1 (+0.7) | −0.3 (−0.04) | **REJECT** — exact mirror, no edge |
| gap-fade | −1.2 (−0.8) | **+13.5 (+7.5)** | **+15.7 (+9.9)** | **REJECT at cost — real-but-sub-cost on stocks** (see below) |
| gap-cont | +1.2 (+0.8) | −13.5 (−7.5) | −15.7 (−9.9) | REJECT — mirror of gap-fade |
| auc-mom | n=10 trades | n=27 | n=118 | **UNSCORABLE** — 16:30 auction prints exist ~2/483d; the auction increment is not observable in this feed |
| close-trend | +0.4 (+0.4) | −1.0 (−1.7) | −0.4 (−0.7) | **REJECT** — no edge |
| orb15 (15m, idx, 39d) | +2.1 gross | — | — | provisional, sub-cost |
| gap15-fade (15m, idx, 39d) | −1.4 gross | — | — | no edge on indexes |

Net-of-cost (30bp RT) every variant×tier is deeply negative
(−14 to −55bp/trade; portfolio Sharpe −6 to −36, maxDD −49% to
−90%) — expected: unconditional H0 rules pay full cost every day.
The discriminative column is **gross**.

## Per-candidate detail

### 1. Opening-range breakout — REJECT

1h OR = first-hour hi/lo, break confirmed on later bar *closes*.
On stocks the breakout is **significantly anti-predictive gross**
(liq t=−7.0, all t=−8.3, IS/OOS same sign): buying the first-hour
high / selling the low loses ~8bp before costs — SET intraday is
mean-reverting at this horizon, not trending. On indexes ≈0
(t=−0.5). The 15m variant (OR = first 30min, 39d) shows +2.1bp
gross — direction consistent with idx 1h, far too thin and
sub-cost. Dead at every feasible granularity.

### 2. First-hour momentum continuation vs reversal — REJECT

Unconditional sign(first1h)→rest-of-day: gross ≈ 0 everywhere
(idx +2.0bp t=+0.8; liq −1.1; all +0.3). Reversal is the exact
mirror (idx −2.0; liq +1.1; all −0.3 — same |t|, opposite sign).
Clustered edge vs the unconditional rest-of-day baseline:
idx +5.7bp t=1.69 — below the |t|≥2 bar and sub-cost anyway.
Consistent with baseline Q1/Q3 (am→pm weak; jump continuation
real but sub-cost). **No first-hour directional edge survives.**

### 3. Lunch-gap fade — REJECT at cost; the only real gross effect

`lunch_gap = open(14:00 bar)/close(12:00 bar)−1` (morning-close →
afternoon-open repricing); fade it pm_open→day_close.

- **Indexes: nothing** (−1.2bp gross, t=−0.8; 15m precise-window
  check −1.4bp). The effect is stock-level microstructure, not
  index-level.
- **Stocks: real and stable.** liq +13.5bp/trade (day-t +7.5,
  clustered edge +11.7bp t=4.72, p=2e-6); all +15.7bp (t=+9.9,
  edge +15.4bp t=6.52). IS/OOS same sign (+13.5/+13.2 liq;
  +15.2/+16.9 all). Both gap directions contribute — gap-up fade
  +9.4bp, gap-down fade +16.7bp gross on liq (the gap-down side
  is the *long* side — executable without shorting).
- **But net −16.5bp (liq) / −14.3bp (all) at 30bp RT.** Breakeven
  RT ≈ 13.5–15.7bp — roughly half the registry cost bar.
- Caveats before anyone gets excited: (a) `pm_open` = open of the
  14:00 1h bar ≈ pre-open/auction prints, baseline-validated
  ~6bp conservative on *indexes* — for stocks the proxy is
  less verified; (b) edge grows down the liquidity ladder
  (+13.5 liq → +15.7 all), the signature of a
  microstructure/bounce component, not pure alpha; (c) liq-tier
  2024 stub (n=106) was gross-negative (−13bp) — the effect is
  mostly a 2025–26 phenomenon; (d) short side needs SET
  short-sale eligibility — only gap-down-long is cleanly
  executable; (e) survivorship universe.
- **Status: watch-list, not a candidate.** Revisit only if a
  cheaper execution vehicle (<~15bp RT: block/limit orders on
  top-liquid names, gap-down-long-only) or sharper 15m/5m
  accumulation confirms the window. Any revival = new registered
  variant.

### 4. Close-auction drift — REJECT / unscorable

- `auc-mom` (trade the auction increment): **n=10/27/118 trades**
  — Yahoo bars essentially never contain the 16:30–16:40 auction
  print (verified ~2/483 days on 1h, ~2/40 on 15m). The literal
  close-auction trade is not observable in this feed. Reported,
  not scored.
- `close-trend` (afternoon trend pm_open→16:00 continues into
  the final hour+close): gross ≈ 0 everywhere (idx +0.4 t=+0.4;
  liq −1.0 t=−1.7; all −0.4). No drift into the close.

## Scorecard fields (idx tier, headline)

| variant | trades | traded% | gross bp | net bp | hit(gross) | day-t gross | day-t net | portfolio Sharpe | maxDD |
|---|---|---|---|---|---|---|---|---|---|
| orb1h | 1,707 | 71% | +2.6 | −27.3 | 0.48 | −0.53 | −17.3 | −12.3 | −75.7% |
| fh1-cont | 2,342 | 97% | +2.0 | −28.0 | 0.52 | +0.84 | −12.3 | −8.9 | −74.4% |
| fh1-rev | 2,342 | 97% | −2.0 | −31.9 | 0.48 | −0.84 | −14.0 | −10.1 | −78.6% |
| gap-fade | 2,234 | 93% | −1.2 | −31.2 | 0.48 | −0.78 | −18.7 | −13.5 | −77.8% |
| gap-cont | 2,234 | 93% | +1.2 | −28.7 | 0.50 | +0.78 | −17.1 | −12.4 | −74.9% |
| auc-mom | 10 | 0.4% | −7.6 | −37.5 | — | — | — | — | — |
| close-trend | 2,323 | 97% | +0.4 | −29.6 | 0.46 | +0.43 | −46.2 | −33.3 | −75.9% |

(liq/all tier rows in the JSON; portfolio stats are net-of-cost
equal-weight daily-mean equity — all deeply negative as expected
for unconditional H0 rules paying 30bp RT daily.)

## Verdict & recommendation

**All four pre-registered candidates fail the cost bar.** Three
(orb1h, fh1-cont/rev, close-trend) have ~zero gross edge; orb1h
is actively anti-predictive on stocks; auc-mom is unscorable
(missing auction prints). The single real gross effect —
stock-level lunch-gap fade (+13.5–15.7bp, day-t ~8–10, IS/OOS
stable) — needs ≤~15bp RT to survive, below the registry 30bp
convention.

**Recommendation: REJECT the eval1 candidate slate.** Per the
card, this pass is discovery only — the God does not get promoted
on this evidence. The Session/Intraday God remains alive solely
on its pre-existing incumbent: **CAND-1 breadth-conditioned
afternoon momentum tilt** (baseline 2026-12-14, INCUBATE
forward-paper), which is unaffected by this result. If CAND-1's
forward paper also fails, the God retires cheaply. The
lunch-gap-fade stock effect is logged as a sub-cost watch item —
it is the strongest gross signal this archive has produced and
is worth one cheap re-look once 15m/5m depth passes ~6 months
(sharper pm_open window) or a sub-15bp execution vehicle exists.

Registry: `session-intraday` entry updated — status stays
`candidate` (no active paper ledger), decision records the
eval1 reject + watch item. Wiki `Reports:Trading-Gods/Session-Intraday`
updated to match.

## Caveats

- **Survivorship**: stock tiers = current SET100 constituents +
  JTS; delisted names absent. Index-tier numbers preferred;
  stock-tier flagged. gap-fade's stock-level edge could partly
  reflect universe selection.
- **Cost model**: flat 30bp RT, no bid/ask in bars. For the
  `all` tier (median ~46M THB/day turnover names) real costs are
  likely *worse* — reject is conservative-leaning, not optimistic.
  For `liq` names limit-order execution could approach ~15–20bp —
  still above gap-fade's ~13.5bp breakeven.
- **pm_open proxy**: open of the 14:00 1h bar ≈ 14:30 afternoon
  open (baseline-validated ~6bp on indexes); for stocks less
  verified — gap measurements carry proxy noise in both
  directions.
- **Auction prints absent**: Yahoo feed lacks ≥16:30 bars ~99.6%
  of days — close-auction strategies are untestable on this data;
  day_close ≈ close(16:00 bar) ≈ 16:30.
- **Multiple testing**: 23 pre-registered scored variants this
  pass (cumulative trials now 1106). gap-fade's gross t≈7.5–9.9
  survives scrutiny; everything else is noise-level.
- **15m/5m depth** (40d/20d) is provisional; both sensitivity
  variants scored on idx tier only, consistent with 1h idx reads.

## Reproduce

```bash
# data: set_intraday archive lives on tony-dell exec checkout
# (gitignored); copy into worktree or point --data at it
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/session_intraday_eval1.py \
  --data experiments/gold-thb-usd-causality/data/set_intraday \
  --out docs/reports/trading-strategy-eval
```

Panel build ~7 min (49,996 symbol-days); writes
`session-intraday-h0-eval1-2026-12-15.json` (~21 variant×tier
cells + 2 sensitivity + daily series for audit).
