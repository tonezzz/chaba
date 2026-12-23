# Signal × horizon screen — what actually predicts, per asset

2026-12-14 · card market-calls-benchmark · scripts `research/signal_screen.py` (daily) + `research/signal_screen_intraday.py` (1h, run on tony-dell)

Question Tony asked: before recording daily market calls, screen which
(signal, asset, horizon) combinations have *any* historical skill —
then only those earn a slot in the Market-Outlook/Scorecard loop.
Computing is cheap; the constraint is honesty about multiple testing.

## Method

- **Daily screen**: 14 assets (XAU, USDTHB, EURUSD, XAU-THB synthetic
  cross, SET/SET50/SET100/SETHD/MAI indexes, TDEX ETF, 4 KAsset fund
  NAVs) × 9 long-bias signals (px>SMA20/50/200, mom5/20/63>0,
  RSI14>50, two composites) × 4 horizons (+1/+5/+20/+60 trading
  days) = **464 cells**.
- **Intraday screen**: SET index 1h bars (~2yr, collector-maintained)
  × 7 signals × 4 bar-horizons (4≈half-day, 7≈1d, 35≈1wk, 175≈1mo)
  = **128 cells**.
- **Survival gate (both screens)**: long-side edge (mean fwd ret when
  signal true − when false) positive in *both* split halves AND
  true-state hit-rate >50% in both halves. "Strong" additionally
  requires rough |t|≥2 (overlap-deflated) and >2%/yr annualized edge
  (daily) / >5% (intraday).
- K-TR emits 0 cells by design: treasury NAV is a smooth accrial —
  every long signal is true ~99% of the time, no contrast exists.

## Daily results — 464 cells → 196 survivors → 75 strong

Strong cells cluster exactly where theory says: **trend/momentum on
SE Asian equity beta at 5–60d horizons**. Top rows (ann. edge, |t|):

| asset | signal | hor | edge/period | hit | t | ann.edge |
|---|---|---|---|---|---|---|
| MAI | mom5>0 | 1d | +0.27% | .57 | 8.3 | 67% |
| MAI | px>sma20 | 1d | +0.26% | .58 | 8.2 | 66% |
| MAI | rsi14>50 | 1d | +0.26% | .58 | 8.0 | 64% |
| MAI | t50&m20 | 5d | +1.07% | .61 | 6.0 | 54% |
| MAI | px>sma200 | 60d | +7.9% | .66 | 2.3 | 33% |
| SET | mom5>0 | 1d | +0.16% | .54 | 5.1 | 40% |
| SET | px>sma20 | 1d | +0.12% | .54 | 3.8 | 30% |
| SET100 | px>sma200 | 60d | +1.9% | .61 | 2.4 | 32% |
| S50 | px>sma20 | 1d | +0.09% | .52 | 2.4 | 22% |
| TDX | t200&m63 | 60d | +2.1% | .60 | — | ~30% |

**Gold is the honest weak spot**: XAU has only 2 surviving cells
(`rsi14>50` @60d, one composite) and XAU-THB only 7 modest ones —
consistent with everything the lab found: gold daily bars reward the
specific hysteresis/ladder structure, not generic MA/momentum states.
USDTHB survivors are all sub-cost (edges ~0.1%/period ≈ noise after
spread). Fund NAVs show inflated hit-rates (0.6–0.8 at 1d) but tiny
edges — NAV smoothing/stale marks, not tradable signal; K-FA's best
ann. edge ~6%/yr barely clears the materiality bar and assumes daily
NAV liquidity that doesn't exist.

## Intraday results — 128 cells → 21 survivors → **0 strong**

Best cell: SET `mom8>0` half-day, edge +0.10%/4bars, hit .52, **t=1.8**
— marginal at best. Everything else t<1.5, and several "survivors"
decay hard h1→h2 (SET100 px>sma200 1d: +0.26% → +0.01%). With ~1yr per
half the test is low-power, but the honest read: **no hourly/half-day
signal on SET indexes clears the bar today.** Re-run as the collector
accumulates (5m/15m still too thin — forward-accumulate only).

## What this means for Market-Outlook calls

Eligible call slots (survivors worth recording, pending forward
scorecard):

- **Daily+ horizon**: SET-complex trend states (px vs SMA200 especially
  at 20–60d) — the portfolio_snapshot `dn`/`up` labels are exactly
  these cells. Gold calls stay *regime/positioning* statements, not
  daily-direction forecasts — the screen confirms no daily gold signal
  exists to borrow confidence from.
- **FX**: nothing survives costs — FX calls stay regime-band
  descriptions (30.90/34.85), not direction.
- **Funds**: NAV trend states are display-only (microstructure noise).
- **Intraday**: no call slots yet — probe-only if recorded at all.

## Caveats (read before quoting numbers)

1. In-sample edges ≠ strategies: no costs, no sizing, overlapping obs,
   signal states persist for weeks (you're really measuring regime
   holding, not daily trading).
2. Secular-bull bias: "long-when-true" states survive trivially in
   rising markets — the split-half + t-stat gates reduce but don't
   eliminate this; the forward Scorecard is the real test.
3. MAI's huge edges reflect its parabolic 2017–21 run; it isn't
   directly tradable anyway — treat as evidence trend-following works
   on THA equity beta, not as an MAI trade signal.
4. Multiple testing: 592 cells total; ~75+21 survivors is more than
   pure noise would give, but effective sample sizes are smaller than
   computed (overlap, regime persistence). Survivors are *candidates*,
   not alpha.

## Files

- `research/signal_screen.py` — daily screen (rerun: ~3s)
- `research/signal_screen_intraday.py` — 1h screen (dell, ~min)
- `data/signal_screen_grid.csv` — full 464-cell grid (worktree-local,
  regenerable)
- Intraday grid: `/tmp/intraday_grid.csv` on tony-dell (regenerable)
