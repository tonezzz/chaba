# Scored variants — set-pairs-zfade + set-resid-mom-ls (OPS-2713, PHASE B–E)

Date: 2027-01-01 · Worktree: `dispatch-wt-20270101-011247-phase-a-cheap-screens-on-set-p`
TRL artifacts: `docs/reports/trading-lifecycle/trading-pairs-hedged-groups-explore/stage-{1,4-*,5,6-*}.json`

Both variants registered in `strategy-registry.json` BEFORE first
score (commits `70b2702`, `ecc0935`). Trials counter 1983 -> 1993.

## Verdicts

| variant | canonical | verdict |
|---|---|---|
| set-pairs-zfade | -25.9% / Sharpe -0.37 (cost-v2) | **dead** (DSR 0.011) |
| set-resid-mom-ls | +72.2% / Sharpe 0.57 / maxDD -16.8% | **marginal** |

## set-pairs-zfade — REJECTED

Frozen rules: monthly PIT roster (756d trailing gates: |corr|>=0.20,
ADF(spread)<0.05, HL[3,60]d, kappa_t>1.96, beta_drift<=0.5,
hurdle>1, both borrowable, liveness<=45d), top-15 by kappa_t; daily
z-fade z_in=2.0/z_out=0.5/z_stop=3.5/max_hold=63d; pair_frac=10%
gross/pair; OLS log-TR hedge beta frozen monthly; cost-v2 both legs
+ 3.5%/yr borrow on every negative-share leg.

- Canonical 2007->2026: **-25.9% total, CAGR -1.49%, Sharpe -0.371,
  maxDD -27.1%**, ann vol 3.96% (mostly cash). SET bench +125.4%.
- Sensitivities: flat-15bps **-22.5%** (Sharpe -0.31); cost-v2 x2
  **-44.7%** (Sharpe -0.75). Negative at EVERY cost level -> the
  gross signal loses, not a cost artifact.
- Exit decomposition (826 entries): z_stop 296 (36% — spreads run
  away = adverse selection at extreme z), roster_drop 345 (42% —
  pairs lose eligibility mid-trade), z_out 163 (20%), time_stop 18.
- Purged/embargoed WF (5y train / 1y test / 63d purge / 21d embargo,
  label_horizon 63d): 19 folds, stitched OOS Sharpe **-0.208**,
  OOS total -10.9%, **DSR = 0.011** (n_trials=7; required Sharpe
  0.71). Recent folds (16-18) Sharpe -1.1 to -2.4 — decaying.
- Oracle bound (Phase D): hindsight-best roster pair per month,
  no costs -> +1342% over 59 opportunistic months. Headroom exists
  only with perfect pair+timing selection; the frozen kappa_t-ranked
  roster cannot capture it.
- Stress replay: net-negative in 5/6 frozen episodes (only bear-2022
  +4.3% — grinding bears favor reversion); worst set-2024-25
  -8.5%/maxDD -10.7%.

**Honest framing check**: the book is market-neutral by construction
(maxDD ~3-10% in crashes vs SET -28%) but it doesn't earn — beta
dampening without alpha, exactly the failure mode the spec warned
about. Dead; do not re-run under new z-bands without new mechanism
evidence.

## set-resid-mom-ls — MARGINAL

Frozen rules: monthly EW top/bottom-tercile on 252d sum of
sector-beta-stripped residual returns; borrow-gated shorts with
next-best substitution; regime6m flat gate (SET mom126<=0); gross
100%; cost-v2 both legs + 3.5%/yr borrow.

- Canonical: **+72.2% total, CAGR 2.76%, Sharpe 0.567, maxDD -16.8%,
  ann vol 5.2%** vs SET +125.4%. 239 rebalances, 101 regime-flat
  months, costs 29% + borrow 27% of equity over 20y.
- Sensitivities: flat-15bps +87.6% (Sharpe 0.65); cost-v2 x2 +38.8%
  (Sharpe 0.35). Positive and graceful at all cost levels.
- DSR: 0.967 at n_trials=3, 0.891 at n_trials=7, **0.143 vs registry
  cumulative ~1993** -> clears the small family, fails the
  program-wide multiple-testing bar. In-sample only; forward OOS is
  the arbiter.
- Stress replay: flat (0.0%) through covid-2020-crash,
  china-deval-2015, set-2020-covid via regime6m gate; bear-2022
  -1.0%/maxDD -3.9%; set-2024-25-political **+5.8%**/maxDD -1.5%.
- Comparison: sector-mom12-ls v2 Sharpe 0.53/maxDD -28.3% —
  resid-mom-ls is comparable on Sharpe with ~11pp smaller maxDD.

**Honest framing**: a defensive diversifier — it lowers beta and
crash drawdowns (partly via the regime gate = deleveraging timing)
more than it adds return. Not standalone alpha; sleeve integration
depends on the OPS-2712 meta-policy layer.

## Phase E — paper

- `set-pairs-zfade`: NOT built — variant dead at verdict; forward
  evidence pointless.
- `set-resid-mom-ls`: `experiments/trading-strategy-eval/
  set_resid_mom_ls_paper.py` emits forward-only monthly ledger rows
  (rules_hash, holdings, short_notional, net_mo, bench_eq, ew_eq)
  in the set_sector_ls_paper.py convention. Verified: emits 0 rows
  until the first post-month-end run (Dec-2026 rebalance lands on
  the Jan-2027 run once month-end data exists) — same cadence as
  the sector paper job. Job installation is follow-up card work
  (job cards need install evidence).

## Reproduce

```
# Phase A screen (~15min)
python3 experiments/trading-strategy-eval/pairs_screen.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval/pairs-screen-2027-01-01

# rosters (~10min) + canonical sim (~5s) + oracle
python3 experiments/trading-strategy-eval/pairs_eval.py \
  --data experiments/gold-thb-usd-causality/data \
  --cost-panel data/cost-model-v2/cost_panel.pkl \
  --out docs/reports/trading-lifecycle/trading-pairs-hedged-groups-explore \
  --skip-sim --workers 8
python3 experiments/trading-strategy-eval/pairs_eval.py ... --rosters <dir>/rosters.pkl --oracle

# purged WF + DSR (~20min)
python3 experiments/trading-strategy-eval/pairs_wf.py ... --rosters <dir>/rosters.pkl

# resid-mom scored book (~25s) + sensitivities
python3 experiments/trading-strategy-eval/resid_mom_book.py ... --cost-mode v2
python3 experiments/trading-strategy-eval/resid_mom_book.py ... --cost-mode flat
python3 experiments/trading-strategy-eval/resid_mom_book.py ... --cost-scale 2.0

# paper ledger (forward-only)
python3 experiments/trading-strategy-eval/set_resid_mom_ls_paper.py \
  --from 2026-12-14 --out ~/set-eval/paper
```
