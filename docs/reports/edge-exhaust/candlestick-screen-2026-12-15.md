# Candlestick-pattern family screen — edge-exhaustion (2026-12-15)

Card: `edge-exhaust-candlestick-screen` (MED-2551) · Machine-readable
artifact: `candlestick-screen-2026-12-15.json` (same dir) · Code:
`experiments/trading-strategy-eval/candle_screen.py` (consolidated
screen) + `clustered_edge.py` (inference) over detectors in
`scripts/candle-backtest.py`.

**Verdict: family screened-negative — no registry candidate.** Zero of
78 pattern×horizon cells is direction-consistent with the candlestick
label after FDR + cost + IS/OOS inspection. All mechanically surviving
cells are *anti-predictive* (bearish labels, positive drift) — a
continuation/beta phenomenon already covered by the dead momentum
variants, not reversal alpha. Documented here as the negative-results
record; registry entry `candlestick-pattern-reversals` = `reject`.

## 1. Tool inventory & convention check (card task 1)

`scripts/candle-backtest.py` (OPS-2096) implements **14 patterns** —
7 bullish + 7 bearish, simplified Nison-textbook rules (body/range
thresholds, 2-of-3 star bodies, tweezer 0.1% tolerance, 3-soldier/crow
engulfing chain). Two properties matter for reading results:

- **Reversal-only by construction.** `detect()` requires a 10-bar
  momentum filter in the *opposite* direction: bullish patterns need
  trend < 0, bearish need trend > 0 (`_trend`, `TREND_LOOKBACK=10`).
  It cannot express continuation signals.
- **No cost or fill model.** It measures raw `close[i] → close[i+h]`
  forward returns (`forward_returns`); consumers supply costs. The
  screen applies the registry convention — **0.15%/side ≈ 30bp round
  trip** (`COST_RT=0.003`; identical to `session_intraday_baseline.py`
  `(1-0.0015)²-1` and the live paper traders' `COST=0.0015`). Fill
  convention is signal-bar **close → close+h trading days**, matching
  the other evals' close-to-close marks (`cc_ret`, day_close→day_close).
  Consistent — no next-open fills anywhere in this family.

Prior art: the 2026-12-08 fact-check (lesson-552bed5c398b, 20-name
survivorship-biased Yahoo universe) found only Evening Star positive
and Shooting Star / Dark Cloud Cover / Bearish Engulfing
anti-predictive. This screen re-tests at scale on PIT data.

## 2. Method (card task 2)

Two legs, same 14 detectors, horizons h ∈ {1, 5, 20} trading days:

| leg | universe | window | symbols |
|---|---|---|---|
| `daily_pit` | `set_pit_stocks/*.csv` gated to SET50∪SET100 PIT membership intervals (`set_constituents_pit.csv`) — delisted names included | ~2005→2026-12 | 287 |
| `intraday_1h` | `set_intraday/*_1h.csv` top-30 by trailing median daily turnover (close×volume) | ~2y of 1h bars (~7 bars/day, ICT) | 30 |

Per cell (pattern × horizon):

- Signal forward returns vs **every bar's** forward return baseline,
  both collapsed to one observation per calendar day
  (`clustered_edge.day_baselines` / `daily_collapsed_edge`) — kills
  same-day cross-correlation, the dominant dependence in these panels.
- **Newey-West t** with lag h−1 so overlapping h-day returns don't
  understate uncertainty. (The v1 pooled-Welch run produced |t|>8 on
  what is really short-term reversal — artifact `candle_screen_2026-12-15.json`
  in `~/set-eval/paper/`; clustered values below are the honest ones.)
- **IS/OOS split-half** on the per-day edge series (median-date split).
- **BH-FDR q=0.05** across each leg's grid (42 + 36 cells).
- Cost: `mean_net = mean_sig − 30bp`; `edge` is the abnormal component
  vs same-day baseline.

Intraday specifics: pattern detection runs on raw 1h bars with the
10-day momentum filter scaled to ~70 bars (~10 sessions × ~7 bars/day);
entry = signal bar's 1h close, exit = last 1h bar close of the trading
day h sessions later. `piercing` and `dark_cloud_cover` dropped on
this leg (<30 signals on 1h).

## 3. Results

### Daily PIT leg — top cells by |t|

| cell | n_sig | n_days | edge | t | p | mean_net | IS edge | OOS edge | BH |
|---|---|---|---|---|---|---|---|---|---|
| inverted_hammer\|h1 | 21,541 | 4,796 | +0.275% | 7.55 | <0.0001 | **−0.052%** | +0.382 | +0.168 | ✓ |
| inverted_hammer\|h5 | 21,470 | 4,791 | +0.276% | 4.19 | <0.0001 | **−0.036%** | +0.358 | +0.194 | ✓ |
| three_black_crows\|h1 † | 810 | 630 | +0.283% | 3.86 | 0.0001 | +0.056% | +0.220 | +0.346 | ✓ |
| shooting_star\|h5 † | 19,126 | 4,565 | +0.147% | 2.70 | 0.0069 | +0.244% | +0.124 | +0.169 | ✓ |
| tweezer_top\|h1 | 20,363 | 4,455 | +0.054% | 2.27 | 0.0230 | −0.193% | −0.000 | +0.109 | ✗ |
| evening_star\|h20 | 1,979 | 1,338 | +1.042% | 1.99 | 0.0471 | +1.472% | +2.303 | **−0.218** | ✗ |

† = mechanical survivor of the FDR+cost+sign rule — but see §4.

The strongest *direction-consistent* cells (`inverted_hammer`, a
bullish label) are statistically significant yet **net-negative**
after the 30bp round trip — the edge does not clear costs. The
2026-12-08 headline pattern `evening_star|h20` collapses under honest
inference: p=0.047 does not survive BH across 42 cells and the edge
flips sign IS→OOS (+2.30% → −0.22%).

### Intraday 1h leg — top cells by |t|

| cell | n_sig | n_days | edge | t | p | mean_net | IS edge | OOS edge | BH |
|---|---|---|---|---|---|---|---|---|---|
| three_black_crows\|h20 † | 135 | 96 | +3.266% | 3.79 | 0.0001 | +2.543% | +4.167 | +2.364 | ✓ |
| bearish_engulfing\|h5 † | 2,441 | 453 | +0.529% | 3.96 | 0.0001 | +0.438% | +0.510 | +0.548 | ✓ |
| tweezer_top\|h5 † | 6,775 | 465 | +0.511% | 3.88 | 0.0001 | +0.282% | +0.420 | +0.602 | ✓ |
| shooting_star\|h1 † | 5,558 | 467 | +0.300% | 5.75 | <0.0001 | +0.007% | +0.247 | +0.353 | ✓ |
| shooting_star\|h5 † | 5,503 | 463 | +0.459% | 3.57 | 0.0004 | +0.400% | +0.250 | +0.667 | ✓ |
| evening_star\|h1 † | 481 | 288 | +0.274% | 2.78 | 0.0054 | +0.008% | +0.298 | +0.249 | ✓ |

All six are `dir = −1` (bearish labels) with **positive** forward
returns — anti-predictive. Best direction-consistent cell,
`inverted_hammer|h1`, is p=0.058 (not rejected) and net-negative.

## 4. Why the mechanical survivors don't qualify (card task 3)

The FDR+cost+sign rule flags 8 cells total (2 daily + 6 intraday).
Inspection rejects all of them as candlestick edges:

1. **Zero direction-consistent survivors in 78 cells.** Every flagged
   cell carries a *bearish* label (`shooting_star`, `tweezer_top`,
   `bearish_engulfing`, `evening_star`, `three_black_crows`) yet shows
   *positive* forward returns — the textbook reversal claim is
   falsified; what remains is continuation/drift.
2. **The abnormal component doesn't clear costs.** `edge` (signal vs
   same-day baseline) is what the pattern adds; for `shooting_star|h5`
   it is +0.147% < 30bp RT. Positive `mean_net` comes from market beta
   (baseline itself drifted up ~0.4%/5d), not pattern alpha — any
   always-long basket harvests the same.
3. **Economically nil where it isn't.** `three_black_crows|h1` nets
   +0.056%/trade; `evening_star|h1`/`shooting_star|h1` on 1h net
   ~0.01% — noise after costs. `three_black_crows|h20` (+2.5% net)
   rests on 135 signals / 96 days — too thin to carry a candidate.
4. **One correlated bet, twice.** Daily and intraday survivors are the
   same phenomenon (post-uptrend continuation in TH large caps), not
   independent edges; it overlaps the momentum family already recorded
   `dead`/`p-it-artifact` in the registry.
5. **Regime caveat on the 1h leg.** ~2y of large-cap bars in a rising
   window; `shooting_star|h5` IS-half t = 1.51 (insignificant) — the
   significance is concentrated in the recent regime, the classic
   signature of drift rather than skill.

**Only directional hint worth carrying forward** (mirroring the
mean-reversion precedent): the *inverted* versions — buy after
bearish-labelled 1h/daily reversal shapes in an uptrend — i.e. a
continuation/momentum variant. That is a different hypothesis from the
candlestick family and belongs to the momentum program, not this card.

## 5. Negative-results record

- Family `candlestick-pattern-reversals` → registry `status: reject`
  (screen-level; not promoted to full eval — no direction-consistent
  cell survived inspection).
- Do not re-test Nison reversal rules on SET daily or 1h bars: the
  detectors are reversal-only by construction and the reversal premise
  is falsified at this cost bar. Any revival must be a *continuation*
  spec scored under the momentum family's contract.
- Trial-count note: this screen adds ~78 scored cells (42 daily + 36
  intraday) to the multiple-testing census (`multiple_testing_census.py`
  `signal-screens` row updated accordingly).

## Reproduce

```bash
python3 experiments/trading-strategy-eval/candle_screen.py \
  --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --legs daily,intraday --out candle_screen.json
```

(Data dirs are gitignored lab data — run on tony-dell exec checkout or
any host holding `set_pit_stocks/`, `set_intraday/`,
`set_constituents_pit.csv`.)
