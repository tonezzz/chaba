# Scheduled-event window FADES — hypothetical short backtest + avoid-long overlay

**Date:** 2026-12-18 · **Card:** lab-event-window-fade-study
**Follow-up to:** OPS-0077 (`2026-12-18-scheduled-event-preposition-backtest.md`)
— 19/50 scheduled-event LONG rules significantly underperformed
era-matched placebo (bot_mpc median p_beat ≈ 0.995). This study tests
the inverse hypothesis, pre-registered before scoring: is the edge on
the short/fade side, and can it be harvested without shorting?

## TL;DR — VERDICT: NOT TRADEABLE (adverse selection is real but sub-cost)

- **Leg (a) hypothetical fade: 3/50 nominal survivors, all fragile.**
  `set_index_review_{SET,petrochem_utilities}_short` +
  `set_index_review_SET_avoid` — every one has **n=10** (the smallest
  class), p_beat 0.079–0.087, and fails Bonferroni (α=0.10/50=0.002).
  Mean edge ≈ +0.4–0.9%/window carried by two selloff windows
  (2024-12-18, 2025-06-16).
- **The adverse selection is RELATIVE, not absolute.** Pooled across
  the 4 TH classes, mean event-window gross returns are ≈ breakeven:
  SET −0.26%, autos +0.39%, electronics +0.50%, operations −0.61%,
  petrochem −0.12% per 10-day window. Random same-era windows are
  *more* profitable (strong 2021–26 drift, e.g. petrochem placebo
  ≈ +4.4%/window) — so event windows "underperform placebo" while
  still being ~flat-to-positive. Fading a +0.3% window loses money
  after ~0.7% costs + borrow; there is no absolute decline to harvest.
- **Leg (b) avoid-long overlay: no basket improves Sharpe.** Union of
  all 4 TH classes' windows (49–112 windows → 28–67 merged, 3–7% of
  days flat): best ΔSharpe = **+0.004** (operations) vs the card's
  +0.1 proposal gate — **no overlay card proposed**. Per-window avoid
  edges are −0.09% to −1.20% (cost drag dominates).
- **TH expressibility is no longer zero — but moot.** SET approved
  leveraged/inverse ETFs 2025-03; **BCAP SET50 Daily Inverse ETFs
  (−1X `1I01BSET50`, −2X `2I01BSET50`) have traded since 2025-09-26**,
  and SET short-sale rules cover SET100/ETF/DR names under
  Zero-Plus/Uptick. However they track **SET50 TRI only** — none of
  the sector baskets are expressible — and even the SET-basket fade
  sits below the cost hurdle. The lane stays retired.

## Method

Script: `experiments/fdi-sector-impact/backtest.py` (extended,
additive — long mode untouched) + new
`experiments/fdi-sector-impact/research/avoid_overlay.py`.
Rule spec: `{id, class, basket, market, entry_offset_days,
exit_offset_days, direction}` with `direction ∈ {long, short, avoid}`.
Window fixed at **t−5 → t0+5** (the OPS-0077 "pre" geometry the
underperformance cluster was found on). t0 / costs / baskets identical
to OPS-0077.

**Pre-registered batch**
(`experiments/fdi-sector-impact/research/backtest_rules_fade.yml`,
committed before the run): PRIMARY = 4 TH scheduled classes
(bot_mpc, set_index_review, motor_show, moc_trade_monthly) × 5 baskets
(autos, electronics, operations, petrochem_utilities, SET) ×
{short, avoid} = 40 rules. SECONDARY = fomc → TH transmission × 5
baskets × {short, avoid} = 10 rules. **50 total** — same family size
as OPS-0077; Bonferroni α = 0.002 disclosed.

**Cost model (per window, on notional):**
- `short` (hypothetical sell-short t−5 → buy-to-cover t0+5): open leg
  commission+spread 30bps; cover leg commission+spread+STT 40bps;
  borrow **1%/yr prorated** over held days (`--borrow-apr 0.01` — no
  TH borrow-rate data exists; stated assumption per spec). Net =
  `(1−co) − (1+w)(1+cc) − borrow`.
- `avoid` (always-long basket, flat during (t−5, t0+5]): per-window
  edge vs buy-and-hold = `(1−cs) − (1+w)(1+cb)` (sell at entry close
  pays sell_frac incl. STT, rebuy at exit close pays buy_frac);
  equity curve zeroes merged flat stretches and charges one
  sell+buy per stretch — overlapping windows merge so no phantom
  wash trades are charged.

**Placebo:** identical era-matched anchor design as OPS-0077 —
anchors pre-filtered to windows the basket can score, restricted to
the real events' t0 span ±60td, same-class exclusion tiers
20→10→0td recorded per rule as `placebo_excl_td`. 200 draws, seed 7,
`--boot 2000`. Survival screen unchanged: one-sided `p_beat` < 0.10
AND real mean net > 0.

**Data:** siamchart full EOD archive bootstrap in this worktree
(87 ticker CSVs through 2026-12-17) + `moc_trade_releases.csv`
(58 monthly rows, tradereport.moc.go.th). Gitignored `data/` —
reproduce below.

## Leg (a) — all 50 fade/avoid rules vs placebo

Sorted by `p_beat` (lower = real windows beat placebo more often for
the direction traded). `net/tr` = mean net per window, `plac/tr` =
placebo mean, `exc/bnch` = mean excess vs SET50 same windows,
`surv` = survives screen (p_beat<0.10 AND mean>0).

| rule_id | n_tr | n_sk | net/tr | plac/tr | p_beat | exc/bnch | tot_ret | sharpe | surv |
|---|---|---|---|---|---|---|---|---|---|
| bot_mpc_petrochem_utilities_avoid | 37 | 1 | -0.62% | -5.06% | 0.000 | -0.59% | +196.4% | 0.21 | n |
| bot_mpc_SET_short | 37 | 1 | -0.62% | -2.83% | 0.000 | -0.59% | -22.3% | -0.18 | n |
| bot_mpc_SET_avoid | 37 | 1 | -0.58% | -2.79% | 0.001 | -0.55% | +1072.6% | 0.34 | n |
| bot_mpc_petrochem_utilities_short | 37 | 1 | -0.66% | -5.10% | 0.001 | -0.63% | -25.4% | -0.12 | n |
| moc_trade_monthly_SET_short | 57 | 0 | -0.48% | -1.47% | 0.001 | -0.26% | -25.7% | -0.19 | n |
| moc_trade_monthly_SET_avoid | 57 | 0 | -0.44% | -1.43% | 0.001 | -0.23% | +1039.0% | 0.33 | n |
| bot_mpc_operations_short | 37 | 1 | -0.16% | -1.92% | 0.005 | -0.13% | -8.4% | -0.04 | n |
| bot_mpc_operations_avoid | 37 | 1 | -0.12% | -1.88% | 0.005 | -0.09% | +840.4% | 0.34 | n |
| fomc_operations_short | 94 | 3 | -0.15% | -1.25% | 0.006 | -0.09% | -19.3% | -0.06 | n |
| moc_trade_monthly_operations_short | 57 | 0 | -0.22% | -1.12% | 0.007 | -0.00% | -15.5% | -0.07 | n |
| moc_trade_monthly_operations_avoid | 57 | 0 | -0.18% | -1.08% | 0.011 | +0.04% | +788.4% | 0.34 | n |
| fomc_electronics_short | 94 | 3 | -0.91% | -2.43% | 0.017 | -0.85% | -68.9% | -0.16 | n |
| fomc_SET_avoid | 94 | 3 | -0.49% | -1.11% | 0.022 | -0.43% | +832.5% | 0.32 | n |
| fomc_SET_short | 94 | 3 | -0.53% | -1.09% | 0.024 | -0.47% | -41.6% | -0.27 | n |
| fomc_operations_avoid | 94 | 3 | -0.11% | -0.71% | 0.044 | -0.05% | +810.9% | 0.34 | n |
| bot_mpc_electronics_short | 37 | 1 | -1.66% | -4.25% | 0.054 | -1.63% | -51.9% | -0.20 | n |
| bot_mpc_electronics_avoid | 37 | 1 | -1.62% | -4.21% | 0.059 | -1.59% | +1038.3% | 0.32 | n |
| moc_trade_monthly_petrochem_utilities_avoid | 57 | 0 | -0.83% | -1.56% | 0.072 | -0.62% | +135.2% | 0.19 | n |
| moc_trade_monthly_petrochem_utilities_short | 57 | 0 | -0.87% | -1.60% | 0.076 | -0.66% | -42.8% | -0.21 | n |
| fomc_electronics_avoid | 94 | 3 | -0.87% | -1.79% | 0.077 | -0.81% | +1063.7% | 0.32 | n |
| set_index_review_SET_avoid | 10 | 1 | +0.45% | -0.66% | 0.079 | +1.08% | +1410.1% | 0.36 | **Y** |
| set_index_review_SET_short | 10 | 1 | +0.41% | -0.77% | 0.086 | +1.04% | +3.8% | 0.07 | **Y** |
| set_index_review_petrochem_utilities_short | 10 | 1 | +0.88% | -1.35% | 0.087 | +1.51% | +7.7% | 0.08 | **Y** |
| set_index_review_petrochem_utilities_avoid | 10 | 1 | +0.92% | -0.91% | 0.115 | +1.55% | +295.1% | 0.24 | n |
| set_index_review_operations_avoid | 10 | 1 | +0.61% | -0.46% | 0.170 | +1.24% | +933.2% | 0.35 | n |
| set_index_review_operations_short | 10 | 1 | +0.57% | -0.46% | 0.176 | +1.20% | +5.7% | 0.08 | n |
| motor_show_autos_short | 2 | 7 | +1.10% | -0.88% | 0.246 | -0.11% | +1.8% | 0.04 | n |
| motor_show_autos_avoid | 2 | 7 | +1.13% | -0.80% | 0.260 | -0.07% | -6.2% | 0.01 | n |
| motor_show_operations_short | 8 | 1 | -0.25% | -0.36% | 0.433 | -0.24% | -2.5% | -0.04 | n |
| motor_show_petrochem_utilities_short | 8 | 1 | -0.55% | -0.73% | 0.481 | -0.54% | -5.1% | -0.05 | n |
| fomc_petrochem_utilities_avoid | 94 | 3 | -0.85% | -0.89% | 0.492 | -0.79% | +80.1% | 0.16 | n |
| moc_trade_monthly_autos_short | 29 | 28 | -0.86% | -0.88% | 0.509 | -0.83% | -25.7% | -0.11 | n |
| motor_show_SET_avoid | 8 | 1 | -0.94% | -0.92% | 0.513 | -0.93% | +1238.4% | 0.35 | n |
| motor_show_operations_avoid | 8 | 1 | -0.21% | +0.01% | 0.525 | -0.20% | +847.4% | 0.34 | n |
| fomc_autos_avoid | 19 | 78 | -0.74% | -0.60% | 0.566 | -1.28% | -17.7% | -0.05 | n |
| fomc_autos_short | 19 | 78 | -0.78% | -0.64% | 0.584 | -1.32% | -18.6% | -0.07 | n |
| set_index_review_autos_short | 4 | 7 | -1.52% | -0.67% | 0.603 | +0.51% | -6.3% | -0.08 | n |
| motor_show_SET_short | 8 | 1 | -0.98% | -0.53% | 0.608 | -0.97% | -7.8% | -0.15 | n |
| moc_trade_monthly_autos_avoid | 29 | 28 | -0.82% | -0.55% | 0.627 | -0.79% | -23.6% | -0.09 | n |
| set_index_review_autos_avoid | 4 | 7 | -1.48% | -0.66% | 0.632 | +0.55% | -13.1% | -0.01 | n |
| motor_show_petrochem_utilities_avoid | 8 | 1 | -0.51% | +0.40% | 0.666 | -0.50% | +246.6% | 0.23 | n |
| moc_trade_monthly_electronics_avoid | 57 | 0 | -0.17% | +0.74% | 0.842 | +0.04% | +2340.2% | 0.37 | n |
| set_index_review_electronics_short | 10 | 1 | -2.21% | +0.70% | 0.850 | -1.58% | -22.0% | -0.16 | n |
| moc_trade_monthly_electronics_short | 57 | 0 | -0.21% | +0.70% | 0.858 | +0.00% | -24.8% | -0.01 | n |
| set_index_review_electronics_avoid | 10 | 1 | -2.17% | +1.54% | 0.870 | -1.54% | +1459.9% | 0.34 | n |
| fomc_petrochem_utilities_short | 94 | 3 | -0.89% | -0.36% | 0.872 | -0.82% | -61.5% | -0.25 | n |
| motor_show_electronics_short | 8 | 1 | -5.41% | -1.27% | 0.929 | -5.40% | -35.7% | -0.30 | n |
| bot_mpc_autos_short | 14 | 24 | -1.91% | +0.29% | 0.957 | -2.30% | -25.1% | -0.19 | n |
| bot_mpc_autos_avoid | 14 | 24 | -1.87% | +0.26% | 0.964 | -2.26% | -28.3% | -0.08 | n |
| motor_show_electronics_avoid | 8 | 1 | -5.37% | -0.52% | 0.966 | -5.36% | +1186.1% | 0.32 | n |

(For `avoid` rules `tot_ret`/`sharpe` describe the overlay equity
curve — always-long basket minus flat stretches — vs the SET50
benchmark columns; basket-BH comparison is in the overlay section
below. `exc/bnch` = per-window avoid-edge minus SET50 window return.)

Full machine-readable output (gitignored):
`experiments/fdi-sector-impact/data/bt_fade_{rules,trades,daily,
placebo,skips}.csv` + `bt_fade_summary.json`.

### Mirror-symmetry check (implementation validation)

The fade run reproduces OPS-0077's asymmetric finding from the other
side, as it must: every long rule with p_beat ≈ 1.0 has its short/avoid
twin at p_beat ≈ 0.0 (e.g. `bot_mpc_petrochem_utilities_pre` long
p_beat=1.000 ↔ `_short` p_beat=0.001; `moc_trade_monthly_SET_t0`
family likewise). Long net −0.78% ↔ short net −0.66% on the same
windows — consistent given the different cost stacks. The direction
plumbing is verified by construction.

### The three nominal survivors — why they don't count

All three are `set_index_review` (n=10 scored of 11 class events):

1. **n=10 is the smallest cell in the study** and the edge is carried
   by two windows: 2025-06-16 (SET −6.4%, petrochem −4.4%,
   operations −11.6% gross — a broad selloff into the H1-2026 index
   review) and 2024-12-18 (all three negative). Ex those two, the
   remaining 8 windows are ≈ breakeven.
2. **p_beat 0.079–0.087 clears the unadjusted 0.10 bar only** —
   Bonferroni α=0.002 and even Benjamini-Hochberg q=0.10 leave all
   three short (ranked against 50 trials).
3. **The windows aren't event-specific down-moves.** SET50 over the
   same windows was also negative on the big dates (bench_gross
   −5.9% on 2025-06-16); excess vs bench is +1.0–1.5%/window — real
   but small, and n=10 cannot support it.
4. Even taken at face value the prize is tiny: ~2 events/yr ×
   ~+0.5%/window ≈ **+1%/yr on notional** before instrument costs —
   below the noise floor of the estimate itself.

## Leg (b) — pooled avoid-long overlay

`research/avoid_overlay.py`: per basket, the UNION of all 4 TH
classes' scored [t−5, t0+5] windows → merged flat mask → daily
strategy return (basket return off-window, 0 on-window, one
sell+buy per merged stretch). Benchmark = same basket buy-and-hold.
Placebo = 200 draws; per class, n_scored anchors sampled with
replacement from that class's era-matched, scorable-pre-filtered,
exclusion-tiered pool (tiers recorded per basket×class — 10/20td as
in leg a). Gates (card spec): ΔSharpe > 0.1 AND n_merged ≥ 30 AND
p_sharpe < 0.10.

| basket | class windows | merged | flat % | Sharpe BH→avoid | ΔSharpe | p_sharpe | mean edge/win | p_edge | propose |
|---|---|---|---|---|---|---|---|---|---|
| autos | 49 | 28 | 2.9% | 0.007→−0.076 | −0.083 | 0.645 | −1.09% | 0.805 | no |
| electronics | 112 | 67 | 6.8% | 0.353→0.329 | −0.023 | 0.590 | −1.20% | 0.570 | no |
| operations | 112 | 67 | 6.8% | 0.342→0.346 | **+0.004** | 0.045 | −0.09% | 0.005 | no |
| petrochem_utilities | 112 | 67 | 6.8% | 0.229→0.178 | −0.051 | 0.460 | −0.58% | 0.000 | no |
| SET | 112 | 67 | 6.8% | 0.355→0.319 | −0.035 | 0.380 | −0.44% | 0.000 | no |

Reads:

- **operations is the only cell where event-calendar avoidance beats
  random-calendar avoidance** (p_sharpe=0.045, p_edge=0.005): its
  windows are significantly less profitable than matched random
  windows (mean edge −0.09% vs placebo −1.23%). But the absolute edge
  is ≈ 0 — the windows are ~breakeven, so avoiding them neither gains
  nor loses meaningfully; ΔSharpe +0.004 is noise.
- **SET and petrochem show the same relative adverse selection**
  (p_edge=0.000: event windows significantly less profitable than
  random) yet pooled window gross is only −0.26%/−0.12% — again
  sub-cost.
- **Crash-skew footnote:** `moc_trade_monthly × electronics` avoid
  windows contain 16 sub-−5% days (cumulative −35.6% window return);
  skipping them lifts total return +2340% vs +1817% BH via convexity
  — but ΔSharpe is only +0.02 and p_sharpe=0.59 says random windows
  do the same. Not event-specific evidence.
- Autos is data-limited (TOYOTA80/HONDA19 coverage from ~2024;
  basket BH ≈ −8% over the span) — its numbers are the weakest in
  the study, disclosed not hidden.

## TH expressibility — what the fade could actually trade

- **Inverse ETFs now exist:** SET approved L&I ETFs 2025-03-16;
  BCAP SET50 Daily Inverse ETFs **1I01BSET50 (−1X)** and
  **2I01BSET50 (−2X)** have traded on SET since **2025-09-26**,
  benchmarked to SET50 TRI total return (~1.07%/yr fee, daily-reset
  decay). Only ~3 months of live history — the instrument itself
  can't be backtested, only the index windows can.
- **Short-sale framework:** SET allows shorting SET100 constituents,
  single-stock-futures underlyings, ETFs, DRs/NVDRs under
  Zero-Plus/Uptick price rules — not a general retail short, and
  borrow terms for a 10-day event fade are unverified.
- **Coverage gap:** neither instrument expresses the sector baskets
  where most of the (fragile) signal lives. Only the SET/SET50 basket
  rules are expressible — and those windows are ~breakeven gross
  (pooled mean_w −0.26%), below the ~0.7% RT + ~1%/yr borrow hurdle.
- **Bottom line:** even where an instrument now exists, the measured
  edge does not clear costs. No calendar-overlay card proposed
  (gate: ΔSharpe>0.1 & n≥30 & p_sharpe<0.10 — best cell +0.004).

## Verdict

The OPS-0077 asymmetric finding **replicates from the short side**
(mirror p_beat symmetry) but does **not** convert into P&L: adverse
selection is relative-to-placebo, windows are ≈breakeven absolute,
and the ~0.7% RT + borrow cost stack exceeds the residual edge
everywhere except one n=10 cell that fails family-wise correction.
The avoid-long overlay — the only version executable on the YLG book
today — shows no Sharpe improvement on any basket. **Lane stays
retired**; the harness (`direction: short|avoid`, `avoid_overlay.py`)
remains for re-score if the calendar accumulates more events or a
sector-inverse instrument appears.

## Reproduce

```bash
cd experiments/fdi-sector-impact
uv venv .venv && uv pip install --python .venv/bin/python \
    pandas numpy pyyaml scipy
# data/set_stocks/*.csv via fetch_set_archive.py (bootstrap ~102MB)
# data/moc_trade_releases.csv via fetch_moc_trade.py fetch_releases()
.venv/bin/python backtest.py \
    --rules research/backtest_rules_fade.yml \
    --placebo 200 --boot 2000 --seed 7 --borrow-apr 0.01 --out bt_fade
.venv/bin/python research/avoid_overlay.py --draws 200 --seed 7
# outputs: data/bt_fade_{rules,trades,daily,placebo,skips}.csv +
#          _summary.json ; data/avoid_overlay_{baskets,draws}.csv +
#          _summary.json
```
