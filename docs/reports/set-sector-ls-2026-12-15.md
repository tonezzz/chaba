# SET sector momentum — dollar-neutral LS eval — 2026-12-15

Card: `set-sector-momentum-dollar-neutral-long-0bda5d` (OPS-2602).
Sibling of `research/set_sector_rotation.py` (eval
`set-sector-rotation-2026-12-14.md`). Machine-readable artifact:
`set-sector-ls-2026-12-15.json` (same directory). Eval code:
`experiments/gold-thb-usd-causality/research/set_sector_ls.py`.

## Verdict (up front)

**Hypothesis REJECTED — the spread does not survive bear regimes.**
With SET trailing-6m momentum ≤ 0 (the current FLAT-gate state), the
fine-level mom12 long/short spread is **negative gross** (−5.25%/yr,
t=−0.76, n=102 months) and worse net of any cost scenario. The sector
signal is not hiding under the long-only beta — momentum crashes with
the market, same as the 2026-12-14 eval found for the gross spread.

**But the LS *structure* is a better vehicle when gated.** Fine mom12,
dollar-neutral, gated flat in down regimes: +405.8% total, CAGR 8.53%,
Sharpe 0.75, maxDD −25.8% — vs the live long-only gated ledger
+358.3%, CAGR 7.97%, Sharpe 0.55, maxDD −44.1%. Removing beta roughly
halves the drawdown and lifts Sharpe ~36% for a similar total return.
That improvement survives the asymmetric short-cost case (0.15% long /
0.45% short: +305.5%, Sharpe 0.65).

**Implementability caveat (binding):** Thai single-stock shorting is
restricted to the SET short-sale list with limited borrow; practical
expression is CFD/total-return swaps on large caps or sector ETFs
(which are thin). Bottom-tercile fine sectors (FASHION, FIN, etc.) are
exactly the names where borrow/CFD coverage is worst. So the honest
summary is: *the spread exists only in up regimes, survives costs
there, and the gated LS is better risk-adjusted than long-only — but
the short leg is the hard part to actually trade.* Pair/CFD structures
are the plausible route; a pure stock-borrow LS is not.

## Method

- Same panels as `set_sector_rotation.py`: union of SET50+SET100 PIT
  members, `set_pit_stocks/` daily closes, liveness ≤45 days, month-ends
  = last trading day per month, group = EW mean of eligible member
  monthly returns (≥2 members). Fine level = `sector` code (27 groups
  with history), coarse = `industry` (8 groups).
- LS portfolio: +1/n_top per top-tercile group, −1/n_bot per
  bottom-tercile group (each leg sums to 1, dollar-neutral, gross 2×).
  Monthly rebalance; signal = compounded trailing-L group returns.
- Costs charged per leg on |Δw|: `sym15` 0.15%/0.15%,
  `asym_15_45` 0.15%/0.45% (short leg 3× — borrow/CFD premium),
  `flat30` and `flat50` stress both legs. Turnover split long/short so
  a leg flip is charged on both sides.
- Regime: SET trailing-6m return at the rebalance month-end > 0
  (tradeable; identical convention to the 2026-12-14 H2 `upT6m`).
- Gated variants hold zero weights in down months; turnover on the
  gated weight path is recomputed so close/reopen costs are charged.
- Validation: my in-script LO gated reconstruction reproduces the live
  ledger (+358.7% vs ledger +358.3%, Sharpe 0.55 both) — methodology
  matches `live/set_sector_paper.py --regime6m`.

## Results — fine level (primary)

Gross and net top-minus-bottom next-month spread, annualized; t =
mean/se; n=239 months (2007-01 → 2026-11 earned months).

| lookback | gross ann% (t) | net sym15 ann% (t) | net asym15/45 ann% (t) | net flat30 ann% (t) | net flat50 ann% (t) |
|---|---|---|---|---|---|
| mom1 | 7.48 (2.21) | 2.8 (0.82) | -1.94 (-0.57) | -1.89 (-0.56) | -8.14 (-2.38) |
| mom3 | 6.23 (1.95) | 3.54 (1.11) | 0.8 (0.25) | 0.86 (0.27) | -2.72 (-0.85) |
| mom6 | 3.79 (1.04) | 1.88 (0.51) | -0.08 (-0.02) | -0.03 (-0.01) | -2.58 (-0.7) |
| mom12 | 7.73 (1.94) | 6.47 (1.62) | 5.17 (1.29) | 5.21 (1.3) | 3.53 (0.88) |

### Regime-conditioned spread — the card's core question

| lookback | regime | n | gross ann% (t) | net sym15 ann% (t) | net asym ann% (t) |
|---|---|---|---|---|---|
| mom1 | up | 137 | 14.87 (3.55) | 10.23 (2.43) | 5.53 (1.31) |
| mom1 | down | 102 | -2.44 (-0.45) | -7.19 (-1.32) | -11.98 (-2.2) |
| mom3 | up | 137 | 13.39 (3.60) | 10.81 (2.90) | 8.18 (2.18) |
| mom3 | down | 102 | -3.38 (-0.62) | -6.22 (-1.14) | -9.10 (-1.67) |
| mom6 | up | 137 | 11.92 (2.85) | 10.08 (2.41) | 8.22 (1.96) |
| mom6 | down | 102 | -7.13 (-1.13) | -9.13 (-1.45) | -11.23 (-1.78) |
| mom12 | up | 137 | 17.40 (3.84) | 16.20 (3.57) | 15.03 (3.30) |
| mom12 | down | 102 | -5.25 (-0.76) | -6.59 (-0.95) | -8.06 (-1.16) |

Every lookback tells the same story: strong positive spread in up
regimes (mom12: +17.4%/yr gross, survives even 50bps flat costs at
+13.4%/yr t=2.93), **negative in down regimes at every cost level**.
The current FLAT gate is not an artifact of long-only beta — the
cross-sectional spread itself inverts when the market trend breaks.

### Equity comparison — fine mom12 (earned months 2007-01 → 2026-11)

| variant | total% | CAGR% | Sharpe(mo) | maxDD% |
|---|---|---|---|---|
| LS always-on (sym15) | 162.5 | 5.00 | 0.36 | -58.3 |
| **LS gated sym15** | **405.8** | **8.53** | **0.75** | **-25.8** |
| LS gated asym 15/45 | 305.5 | 7.33 | 0.65 | -29.2 |
| LO top-tercile ungated | 330.2 | 7.65 | 0.43 | -59.0 |
| LO gated (≈ live ledger) | 358.7 | 8.00 | 0.55 | -44.1 |
| SET buy-hold (bench) | 120.0 | ~4.4 | — | — |
| EW-all-PIT (bench) | 47.5 | — | — | — |

Gated LS monthly stats: sym15 ann 8.84%/yr-equiv, t=3.33, hit 36.8%
(zero-return flat months count in n=239); asym ann 7.73%, t=2.91.
Live ledger `port_ret_mo`: mean 0.798%/mo (ann 9.58% on invested
months only), hit 34.3%, t=2.60, total +358.3%, Sharpe 0.55, maxDD
−44.1%.

Reading: LS-always-on is *worse* than LO-ungated (the negative
bear-regime spread bleeds). LS-gated beats LO-gated on Sharpe and
maxDD because the short leg harvests the bottom-tercile decline
instead of just sitting flat — but only while the gate is up. In down
months both variants sit flat; LS pays extra close/reopen turnover
(already charged).

## Coarse level (8 groups) — same pattern, weaker

| lookback | gross ann% (t) | net sym15 ann% (t) | net asym15/45 ann% (t) | net flat30 ann% (t) | net flat50 ann% (t) |
|---|---|---|---|---|---|
| mom1 | 4.47 (1.45) | -0.41 (-0.13) | -5.29 (-1.70) | -5.29 (-1.70) | -11.80 (-3.78) |
| mom3 | 1.76 (0.53) | -1.11 (-0.33) | -3.78 (-1.13) | -3.97 (-1.19) | -7.80 (-2.34) |
| mom6 | 4.58 (1.27) | 2.53 (0.70) | 0.51 (0.14) | 0.48 (0.13) | -2.25 (-0.62) |
| mom12 | 6.01 (1.62) | 4.52 (1.21) | 2.98 (0.80) | 3.03 (0.81) | 1.04 (0.28) |

Regime split (mom12): up +15.41%/yr gross (t=3.33), down −6.62%
(t=−1.13). Coarse gated LS mom12: +289.6%, Sharpe 0.63 vs LO gated
+321.8%, Sharpe 0.55 — LS still better Sharpe, smaller total. Confirms
fine > coarse again.

## Caveats

1. **Short-leg implementability is the binding constraint.** Sector-
   level LS needs shorting the worst third of ~27 fine sectors'
   member stocks. SET short-sale rules cover only designated liquid
   names; borrow is thin and costly (hence the 0.45% short-leg
   scenario — still profitable gated, but real borrow could be worse).
   CFD/total-return-swap market makers quote sector-basket underlyings
   at a spread; sector ETFs are thin. Treat all LS numbers as
   *structure-level* evidence, not a tradable ledger.
2. Same data caveats as the parent eval: current-snapshot sector
   classification, ~43 delisted UNKNOWNs excluded, no terminal
   delisting returns, raw (unadjusted) closes, group EW noise
   (~5–6 stocks/group at fine level).
3. The regime6m gate was selected in-sample on this window (carried
   over from the parent eval) — gated LS Sharpe 0.75 is therefore
   optimistic; the ungated down-regime negativity is the robust part.
4. Multiple testing: 4 lookbacks × 2 levels × 4 cost scenarios × 2
   regimes — the *pattern* (up-regime positive, down-regime negative,
   consistent across lookbacks/costs) is the evidence, not any cell.
5. LS weights are dollar-neutral per leg but gross 2× — financing/
   margin cost on the short notional is inside the short-leg cost
   assumption, not modeled separately.

## Registry / follow-up recommendation

The gated LS variant is a **registry candidate** — better Sharpe and
maxDD than the incumbent `sector-mom12` LO ledger in-sample — but it
should NOT be registered as a new paper ledger until the short-leg
execution question is answered (CFD basket vs ETF pair vs stock-borrow
shortlist coverage for bottom-tercile sectors). Suggested next card:
"sector-LS execution feasibility — short-sale list + CFD coverage of
bottom-tercile fine sectors" before any `set_sector_ls_paper.py`
ledger is wired. The incumbent LO `sector-mom12` ledger stays the live
pilot; this eval does not change it.

## Reproduce

```
# on tony-dell, worktree/exec checkout with lab data staged
cd experiments/gold-thb-usd-causality
python3 research/set_sector_ls.py --from 2007-01-01 \
    --out <repo>/docs/reports   # writes set-sector-ls-2026-12-15.{json,md}
# needs: data/set.csv, data/set_constituents_pit.csv,
#        data/set_pit_sectors.csv, data/set_pit_stocks/*.csv
```
