# Phase A cheap screens — set_pit_stocks_tr pairs + residual momentum (OPS-2713)

Card: `trading-pairs-hedged-groups-explore` · Date: 2027-01-01 ·
Dispatch: `dispatch-wt-20270101-011247-phase-a-cheap-screens-on-set-p`

Zero trials burned — screens only, no scored variants (registry
entries `set-pairs-zfade` / `set-resid-mom-ls` were registered BEFORE
any score per TRL register-first).

## Data

- Panel: `set_pit_stocks_tr` — 288 symbols with >=250d history,
  TR-adjusted daily close (`tr_close`), 10,518 trading days
  1984-01-03 -> 2026-12-29, **includes delisted names** (PIT).
- Borrowable set: 191 names = Bualuang SBL snapshot 2026-12-04
  UNION TFEX SSF underlyings 2026-12-18 (**not point-in-time** —
  bounded caveat, same as sector-mom12-ls).
- Sector map: `set_pit_sectors.csv` **current snapshot** (not PIT).

## (a) Pair discovery — `pairs_screen.py`

Funnel (|daily log-ret corr| >= 0.20 pre-gate, min overlap 504d):

| stage | n |
|---|---|
| symbol universe | 288 |
| all unordered pairs | 41,328 |
| corr gate | 12,688 |
| stats OK (0 errors) | 12,688 |
| EG-coint p < 0.05 | 1,055 |
| strict (coint + HL[3,60] + kappa_t>1.96 + beta_drift<=0.5 + hurdle>1) | **148** |
| — of which both legs borrowable | 55 |
| — of which overlap alive >= 2025 | 94 |

At the screen script's own HL[3,120] range the strict count is 281
(112 borrowable, 194 alive-2025). `pairs_strict.csv` /
`pairs_top50.csv` use the **registered** eval range HL[3,60].

Top hurdle pairs (recent, borrowable): DOHOME|TPIPL 33.0,
BEAUTY|OR 31.7, BAM|MBK 29.8, BANPU|SPRC 26.2, BAM|BCPG 23.5,
AWC|CPALL 22.9, BGRIM|OSP 22.7.

### Sign-bug found and fixed (2027-01-01)

`kappa_t` was computed as `slope/se` of the OU regression
`ds ~ s_lag` — **negative for mean-reverting pairs** (slope < 0).
The `kappa_sig > 1.96` gate therefore selected *divergent* pairs and
strict_pass collapsed to 0. Corrected to `-slope/se` (t-stat of
kappa, positive = significant mean reversion) in both
`pairs_screen.py` and `pairs_eval.py`; strict/top50/gates
regenerated from `pairs_candidates.csv` without re-running the
~15-min stats pass. This is exactly the failure mode the
register-first + frozen-gates discipline exists to catch — caught
here because the funnel printed 0.

## (b) Sector-neutral residual momentum — `residual_momentum_screen`

Signal: strip trailing-252d sector-beta (EW sector return) from each
stock, rank on 252d residual-momentum sum; monthly dollar-neutral
EW top/bottom-tercile LS, shorts borrow-gated, **ungated screen
version (no costs, no regime gate)**.

| metric | value |
|---|---|
| months scored | 431 (1991-01 -> 2026-11) |
| pooled daily LS | +1.94 bp/day (~+4.9%/yr gross) |
| Newey-West t (lag 4) | 1.68, p = 0.093 |
| daily Sharpe | 0.30 |
| split-half mean bp/mo | [+36.3, +42.5] (both positive) |
| positive months | 244/431 (57%) |
| IC (mom vs fwd month, every 3rd ME) | mean 0.049, NW-t 4.24, n=141 |

Read: the **ranking signal is real** (IC t=4.2) but the tercile LS
spread is marginal after clustering (t=1.68) — consistent with the
prior dispatch's maybe-reject (q_BH=0.33). The scored variant
(`set-resid-mom-ls`, cost-v2 + borrow + regime6m gate) is the
contract test.

## Artifacts

- `pairs_candidates.csv` (12,688 rows, all stats + corrected gates)
- `pairs_strict.csv` (148), `pairs_top50.csv` (50)
- `pairs_gates.json` (funnel + frozen gate values + sign-fix note)
- `resid_mom_screen.json`, `resid_mom_ledger.csv` (daily LS series)
- Scripts: `experiments/trading-strategy-eval/pairs_screen.py`

## Caveats

- EG-coint / ADF stationarity on ~20y windows is necessary-not-
  sufficient; regime dependence (correlations -> 1 in crashes) is
  untested at screen level — stress replay is Phase C/D work.
- Borrowable set is a snapshot, not PIT; delisted-name borrow is
  optimistic where snapshots post-date the holding window.
- kappa_t gate is the binding constraint (6/12,688 pass raw
  slope-sign check pre-fix; corrected ~hundreds pass jointly with
  coint) — pair mining is a multiple-testing machine; the Phase C
  family stays small (6 WF cells) deliberately.
