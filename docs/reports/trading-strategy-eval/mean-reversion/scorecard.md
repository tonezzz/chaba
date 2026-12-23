# Mean-Reversion God — evaluation scorecard

Card: `god-mean-reversion` · Generated: 2026-12-15 · Engine: `experiments/trading-strategy-eval/mean_reversion_eval.py`
Machine-readable scorecard: `scorecard.json` (schema `trading-strategy-scorecard/v1`, definition hash `e4570000fa315ece`)

## Verdict: **reject** (registry status: `dead`)

Every variant loses money **net of ~30bp round-trip cost** *and* **gross** over
2016-01-04 → 2026-12-14 on the true PIT universe. The trust diagnostics pass
cleanly, so this is an economic rejection, not a data artifact.

## Headline numbers (spec-faithful symmetric variant `mr-z-sym`)

| metric | strategy | SET100 buy-hold |
|---|---|---|
| total return | **-77.64%** | +19.53% |
| CAGR | -12.79% | +1.64% |
| Sharpe | -0.63 | +0.19 |
| max drawdown | -81.32% | -45.02% |
| exposure | ~100% of days holding | — |

## Variant ladder (all net-of-cost)

| variant | total_ret% | CAGR% | Sharpe | maxDD% | episodes | notes |
|---|---|---|---|---|---|---|
| mr-z-sym (spec) | -77.64 | -12.79 | -0.63 | -81.32 | 922 | symmetric fade |
| mr-z-sym-h (+Hurst<0.45) | -48.76 | -5.93 | -0.42 | -56.80 | 606 | gate blocks ~98% of signals |
| mr-z-long (long-only) | -63.67 | -8.84 | -0.41 | -76.32 | 790 | feasible SET variant |
| mr-z-long-h | -32.56 | -3.54 | -0.27 | -45.61 | 325 | best variant, still deeply negative |
| mr-z-sym-w63 (fixed 63d) | -75.39 | -12.03 | -0.60 | -77.92 | 918 | HL-window robustness |

The Hurst gate *reduces* losses only by trading less — it does not create an
edge. The fixed-63d window confirms the result is not an artifact of the
per-series adaptive window.

## Why it loses — episode anatomy

- 3,561 closed episodes across variants; mean **gross** return **-0.90%**
  (per-variant -0.69% to -1.09%) — negative *before* the ~30bp cost.
- Win rate 54–57% but **negative skew**: median episode +1.2–1.9% (target
  exits at |z|<0.5) vs stop-loss tails at |z|>3.5 that overwhelm the mean.
- Cost adds ~0.3pp per episode on top (net means -1.06% to -1.38%).

## Required diagnostics — all reported

- **ADF per series**: 283/290 pass at 5% on the 63d log-price deviation series;
  only 32/290 pass on the log-price *level* (expected — levels are I(1); the
  deviation series is the correct test and is what gates trading).
- **OU half-life** (OLS Δy on y_lag, κ=−slope): κ>0 for 287/290; median
  half-life **30.8 trading days**; z-window = clip(2·HL,10,126) lands mostly
  in 42–90d.
- **Trust gate**: 281/290 series trusted → variant (a) is **not thin**;
  Engle-Granger pairs (b) not triggered.
- **Rolling Hurst gate**: minimal R/S on trailing 126d **log-returns**
  (levels double-integrate and saturate ~1.0 — returns are the correct
  input). Blocks ~98% of candidates; gated variants still lose.
- **Volume-climax overlay**: ≥3x-volume z-extremes are *least bad*
  (-0.76% mean net vs -1.06% quiet <1.5x, -1.65% elevated 1.5–3x) — the
  hypothesized "climax reverts more" direction holds but is non-monotonic and
  every bucket is net-negative.
- **Side split**: long -1.19% vs short -1.21% mean net — symmetric failure.

## Oracle capture

- Per-episode pseudo-curve oracle (`oracle_replay.window_episode`): 3,556
  episodes; hindsight capture mean **-43.7%** (median +31.1%), constrained
  capture mean **+7.0%** (median +86.1%), mean hindsight regret 12.3pp.
- Canonical basket-position path (`basket_position_episodes`, long-only
  variant): 790 episodes, hindsight capture mean -65.2% / constrained +6.8%.
- Interpretation: even the constrained best-entry/exit menu only matches
  actuals on average — there is no large recoverable timing edge; the
  hindsight gap is regime noise, not a fixable signal.

## FX/XAU sensitivity (variant c)

| series | total_ret% | CAGR% | Sharpe | maxDD% | episodes |
|---|---|---|---|---|---|
| USD/THB | -3.72 | -0.35 | -0.75 | -4.12 | 42 |
| XAU/USD | -4.75 | -0.44 | -0.27 | -5.73 | 91 |

Both negative — the z-fade failure is not specific to SET100 microstructure.

## Contract compliance

- PIT universe: `set_pit_stocks` + `set_constituents_pit.csv` `members_on`
  gates + 45d print liveness; membership masks precomputed per bench day.
- Missing-close policy v3: bounded 60-row ffill for marks; unmarkable series
  breaks excluded from Oracle entry/exit candidates.
- Costs: 0.15%/side on position notional (~30bp RT), applied at entry/exit;
  net-of-cost is the scored number throughout.
- Oracle: basket-position lots/paths/episodes emitted in house schema for
  `mr-z-long` + per-episode pseudo-curve capture for all variants.
- Holdout/verification: rules frozen in card spec 2026-12-15; evaluation
  window ends 2026-12-14 → **verified** (pre-registration window).

## Artifacts

- `scorecard.json` — schema-conformant scorecard
- `mean-reversion-eval.json` — full payload (diagnostics, variants, oracle,
  overlays, fxau)
- `series-diagnostics.csv` — per-series ADF/OU/Hurst-window stats (290 rows)
- `ledger_*.csv` — daily equity/benchmark/holdings per variant
- `episodes-detail.csv` / `oracle-episodes.csv` — 3,561 episode + oracle rows
- `basket-position-{lots,paths,episodes}.csv` — canonical oracle capture
  (long-only variant)

## Reproduce

```bash
# on tony-dell (data is gitignored, lives only there):
cd ~/set-eval/mean-reversion
PYTHONPATH=~/CascadeProjects/chaba/experiments/trading-strategy-eval \
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  mean_reversion_eval.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out out/final2 --jobs 6 \
  --reuse-stats out/full/series-diagnostics.csv   # skips ~35min ADF phase
```
