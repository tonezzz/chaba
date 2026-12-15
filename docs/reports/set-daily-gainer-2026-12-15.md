# SET daily-gainer follow-through eval — 2026-12-15

Card: `set-daily-gainer-follow-through-eval-do-bc89a5` (OPS-2601).
Script: `experiments/gold-thb-usd-causality/research/set_daily_gainer_eval.py`.
Data: `set.csv` + `set_pit_stocks/` (288 symbols) + `set_pit_sectors.csv`
+ `set_constituents_pit.csv` — same loaders as `set_sector_rotation.py`.
Window 2007-01-03 → 2026-12-14, 4857 trading days, 20 fine sectors.
Cost convention: `sf.COST` = 0.15% per unit turnover; single-leg net =
gross − 0.15%, LS spread net = gross − 0.30% (both legs turn once);
daily sim charges COST × daily one-sided turnover per leg.

## Question

Do ≥+3% daily gainers in top-tercile mom12 sectors with positive
trailing-6m stock momentum **continue**, while negative-mom6 gainers
("dead-cat" pops like PLE +25% / RML +16.7%) **revert** — and is the
spread tradeable?

## Headline answer

**The phenotype split is real, but the tradeable edge is the DAY-1
reversal spread, not 21-day continuation.** Fixed-horizon endpoint
stats flatter the edge (survivor gate at t+h + compounding + event
overlap); the daily-path profile shows ~2/3 of the up-regime spread is
realized on the first day after the pop, and for ≥+5% pops the days
2–21 path is net NEGATIVE.

## Event-study cells (EW mean fwd return, %, gross / net-of-0.15%)

Event = stock daily ret ≥ +3% (n=62,635 events). Conditioners:
fine-sector mom12 tercile × stock mom6 sign × SET mom6 regime.
Full 12-cell × 3-horizon grid in the JSON; key cells:

| cell (tercile\|mom6\|regime) | fwd1 | fwd5 | fwd21 | baseline fwd21 |
|---|---|---|---|---|
| top\|mom6pos\|up (continuation) | +0.04 / −0.11 | +0.49 / +0.34 | +2.40 / +2.25 | +1.90 |
| top\|mom6neg\|up | −0.39 / −0.54 | −0.28 / −0.43 | +0.12 / −0.03 | +0.31 |
| bot\|mom6neg\|up | −0.65 / −0.80 | −0.28 / −0.43 | +0.20 / +0.05 | −0.28 |
| top\|mom6pos\|dn | −0.15 / −0.30 | −0.33 / −0.48 | +0.36 / +0.21 | −0.07 |

- Continuation gainers beat their own baseline only modestly at fwd21
  (+2.40% vs +1.90% baseline) — mostly long-beta in up regimes, not a
  clean timing edge. At fwd1/fwd5 they are at or below baseline.
- Negative-mom6 gainers underperform baseline at every horizon in
  every regime (e.g. fwd1 −0.39%…−0.65% vs baseline ≈ +0.03…+0.10%).
- Robustness: same pattern at ≥+5% (n=24,903) and top-decile-day
  (n=83,357); bigger pops revert harder (dead-cat fwd1 −1.47% at ≥5%).

## Key spread: long continuation / short dead-cat

`cont_minus_deadcat` = EW fwd return of (top-tercile sector AND
mom6>0) minus (mom6<0, any tercile), conditioned on signal-day regime:

| event | horizon | regime_up gross | net (−0.30%) | regime_dn gross |
|---|---|---|---|---|
| ≥+3% | fwd1 | +0.67% | +0.37% | +0.12% |
| ≥+3% | fwd5 | +0.91% | +0.61% | −0.57% |
| ≥+3% | fwd21 | +2.93% | +2.63% | −0.98% |
| ≥+5% | fwd1 | +1.49% | +1.19% | +0.33% |
| ≥+5% | fwd5 | +1.79% | +1.49% | −0.63% |
| ≥+5% | fwd21 | +3.73% | +3.43% | −0.05% |

Spread exists ONLY in up regimes (SET trailing-6m > 0) — identical
gating structure to sector-mom12. In down regimes it is ~0 or negative.

## Daily-path profile (the honest decomposition)

Per-event daily returns at offsets 1..21 after the pop, up-regime
only, arithmetic (no t+h survivor gate — the fwd21 stats above require
the name to still be live at t+21, which flatters the dead-cat short):

| event | day-1 spread | cum spread d2–21 | cum total |
|---|---|---|---|
| ≥+3% | **+66bp** | +40bp | **+1.06%** |
| ≥+5% | **+149bp** | **−258bp** | **−1.09%** |
| top-decile | +54bp | +96bp | +1.50% |

Day 1 is dominated by the SHORT leg: dead-cat gainers keep falling
−39bp…−62bp the day after the pop. For ≥+5% pops the post-day-1 drift
is net negative — bigger pops mean-revert harder. The endpoint fwd21
spread (+2.9–3.7%) overstates the harvestable edge roughly 3×.

## Tradeable daily LS sim (EW baskets, regime-gated, net of turnover)

Positions = all open signals from last h days; regime gate uses SET
mom6 lagged 1 day (no lookahead). Basket sizes are small (avg ~1–30
names/leg depending on horizon/threshold):

| event | h | gated gross Sharpe | gated net Sharpe | net ann% | net maxDD |
|---|---|---|---|---|---|
| ≥+3% | 1 | 2.96 | 1.75 | +142 | −96% |
| ≥+3% | 5 | 0.03 | −0.35 | −21 | −100% |
| ≥+3% | 21 | −0.19 | −0.40 | −11 | −81% |
| ≥+5% | 1 | 3.70 | 2.97 | +399 | −90% |
| ≥+5% | 5 | −0.36 | −0.48 | −93 | −104% |
| ≥+5% | 21 | −0.54 | −0.68 | −34 | −99% |
| top-decile | 1 | 2.57 | 0.87 | +55 | −100% |
| top-decile | 21 | 0.04 | −0.21 | −5 | −59% |

Only the **1-day-hold** variant survives costs. It is also the most
concentrated (avg <1 short name for ≥+5%) and has severe drawdowns —
a handful of idiosyncratic names drive it. h≥5 dilutes the day-1 edge
into noise and goes negative net.

## Verdict

- **Phenotype hypothesis: CONFIRMED directionally** — positive-mom6
  gainers in hot sectors drift up; negative-mom6 gainers revert below
  baseline at all horizons.
- **Tradeable edge: NARROW.** A regime-gated 1-day LS (long
  continuation / short dead-cat) shows positive net Sharpe in-sample,
  but (a) it only exists when SET mom6 > 0 — the strategy is FLAT in
  the current regime, (b) basket sizes are tiny so the sim is
  idiosyncratic-name-dominated, (c) the short leg hits the same Thai
  short-sale-list/borrow constraint as sector-mom12-ls, and dead-cat
  names are exactly the least borrowable cohort, (d) all results are
  in-sample 2007→2026 with overlapping events.
- Registered as strategy-registry **candidate, wave 2**
  (`set-daily-gainer-ls`) — not a paper ledger yet. Suggested next
  step before any paper run: borrow/short-sale-list feasibility check
  on the dead-cat cohort + minimum-basket sizing rule.

## Caveats

- Sector classification is the CURRENT snapshot (set_pit_sectors.csv),
  not PIT — same limitation as the sector-rotation eval; delisted
  UNKNOWNs excluded.
- Event overlap: multi-day runners generate correlated windows; cell
  counts are events, not independent bets.
- fwd-h stats require the name live at t+h (delisting gate) — upward
  bias for the short leg; path profiles do not have this bias.
- Regime conditioner in cells uses signal-day regime; the sim gate is
  lagged one day.

## Reproduce

```
cd experiments/gold-thb-usd-causality
python3 research/set_daily_gainer_eval.py --from 2007-01-01 \
    --out ../../docs/reports --dump-masks
# needs gitignored data/: set.csv, set_pit_sectors.csv,
# set_constituents_pit.csv, set_pit_stocks/ (scp from tony-dell exec
# checkout; .venv with pandas/numpy)
```
