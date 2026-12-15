# Sector-Mom12 — unified scorecard (2026-12-15)

Card `god-sector-rotation-contract`. Promotes SET sector rotation from
eval-report status to a registered God under the trading-strategy-
evaluation contract. Machine-readable scorecard: `scorecard.json`
(schema `trading-strategy-scorecard/v1`, definition hash
`cdfb38eb186a7ca4`).

## What is being scored

**SET Sector Momentum 12m + Regime Gate** — monthly: trailing-12m
momentum per fine SET sector (~15 usable industry-groups, EW member
returns, ≥2 members); hold the top tercile (≥6 groups) equal weight;
**flat the month when SET trailing-6m return ≤ 0** (the regime6m gate —
the key insight: unconditional sector momentum is weak, conditioned on
SET trend it is the best surviving SET signal). 0.15%×|Δw| cost.
Source: `set_sector_paper.py --tag sector-mom12 --regime6m`.

## Canonical evidence — PIT-correct rescore + tradeable basket

`experiments/trading-strategy-eval/score_sector_basket.py` (new,
this card) rescores the frozen rules two ways, both on **BoP
(point-in-time) membership** — `members_on` at the rebalance date,
`set_sector_pit_audit.py lag=1` convention:

| leg | window | total | CAGR | Sharpe | maxDD | bench | excess |
|---|---|---|---|---|---|---|---|
| **mark-only group ledger** (registered rules) | 2007-01-31→2026-12-14 | **+362.7%** | 8.02% | 0.56 | −37.4% | +114.2% | +248.5pp |
| **stock-basket daily** (tradeable expression) | 2007-01-03→2026-12-14 | **+339.4%** | 7.70% | 0.59 | −41.5% | +120.0% | +219.4pp |
| live EoP ledger (pre-PIT-fix, →2026-12-11) | 2007-01-31→2026-12-11 | +358.3% | 7.97% | 0.55 | −44.1% | +112.1% | +246.2pp |

Basket conventions: top-tercile fine sectors by mom12 → group-balanced
weights (each group 1/n_groups, members EW inside) → PIT members with
known sector + 45d liveness → regime6m gate → 0.15% cost on Σ|Δw|.
125 rebalances, mean one-side turnover 64.4%, invested 57.2% of days,
mean ~26.8 names per invested month. The basket retains ~94% of the
mark-only return — **the edge is implementable at stock level**, which
was the open execution question (sector ETFs are thin).

Sanity: the BoP group ledger reproduces the stage-6 audit base
(+362.7%/Sharpe 0.56) exactly — same gate, same picks, PIT membership.

## Basket-Oracle (new machinery extension)

`oracle_replay.basket_position_episodes` over the basket's 3,674
position lots → **1,093 closed episodes**
(`sector-basket-oracle.json`, `sector-basket-oracle-episodes.csv`):

- actual episode return: mean +4.92%, median −0.30%
- hindsight capture: mean −59.9%, median −4.4% (actual ÷ hindsight-
  optimal oracle; tail episodes like KCE +188.9% vs +381.9% oracle
  dominate the mean)
- constrained capture: mean −44.0%, median **+70.4%**
- median hindsight regret 11.7pp, constrained regret 2.9pp

Read: episode-level oracle measures *exit timing* on each holding —
not this strategy's edge (monthly selection + regime gate). Constrained
capture median +70% says realistic exits keep most of what the path
offers; the negative hindsight mean is the usual monthly-rebalance
give-back vs a hindsight oracle, same shape as other basket Gods.

## PIT sector-membership check (card item c — DONE)

`docs/reports/edge-exhaust/sector-mom12-pit-2026-12-15.json` +
`research/set_sector_pit_audit.py` (sibling card):

- `set_pit_sectors.csv` **is a current snapshot, NOT point-in-time** —
  same survivorship class as the membership bug, but bounded.
- 7.55% of PIT member-months UNKNOWN sector (42 dead tickers,
  concentrated 2005–2009); excluded names *underperformed* known-sector
  members ~0.5pp/month → exclusion mildly **flatters** group returns.
- Membership churn EoP→BoP is small (789 member-months / 263 months)
  and the BoP rescore slightly **improves** results — lookahead did
  not inflate the edge.
- Residual: historical sector *reclassifications* are invisible to a
  snapshot; SET reclassifies rarely. Accept as bounded caveat;
  rebuild PIT if a sector-history source appears.

Full write-up in registry `pit_sector_check` block.

## Holdout registration (contract items a+b — DONE)

- `registered: 2026-12-14` — exact_rules frozen (registry commit
  ebde817b306); `definition_hash cdfb38eb186a7ca4` unchanged — no rule
  edits since freeze, regime6m gate included.
- `holdout: 2026-12-14 → 2027-03-31` — **frozen forward-OOS window**
  declared today. Scored evidence ends 2026-12-14; first OOS
  month-end decision is 2026-12-31 (monthly `set-sector-paper` job,
  ledger `~/set-eval/paper/ledger_sector_sector-mom12{,-oos}_*` on
  tony-dell). Window covers the ≥63-paper-OOS-day TRL stage-7 gate;
  extension requires re-freeze.
- Verification state: **verified** — evaluation window ends before
  registration AND a frozen holdout is declared. Caveat: the scored
  window doubles as the *selection* window (gate + granularity +
  lookback all tuned on it; DSR 0.21 @ N=1000 fails the
  multiple-testing bar) — `verification.state` certifies discipline
  going forward, not pristine history.

## Verdict recommendation: INCUBATE (keep paper-trading)

Not adopt — in-sample selection bias is real, holdout is embryonic,
sector map is snapshot-not-PIT, basket maxDD −41.5%. Not reject — the
edge survives PIT membership correction, survives stock-level
implementation with costs, the regime gate matches the known
momentum-crash pattern, and the honest-benchmark excess is +219pp.
Forward OOS (holdout → 2027-03-31) is the arbiter; TRL stage-7 needs
≥63 paper OOS days (~2027-02-15).

## Prior evidence folded in

- `docs/reports/set-sector-rotation-2026-12-14.md` — H1 weak-positive
  fine-level mom; H2 regime-conditioned (+17.4%/yr bull vs −5.3%/yr
  bear); H3 fine granularity wins; H4 lead-lag NOT supported.
- `docs/reports/set-sector-ls-2026-12-15.md` — LS variant (registry
  `sector-mom12-ls`, status candidate).
- `docs/reports/trading-lifecycle/edge-exhaust-sector-mom12-pit/
  stage-6.json` + `stage-7.json` — TRL verdict marginal; stage-7
  gated on ≥63 paper OOS days from 2026-12-14.
- `docs/reports/edge-exhaust/sector-mom12-pit-2026-12-15.json` — PIT
  audit numbers above.
- Registry `multiple_testing` block — DSR 0.21 @ N=1000.

## How to verify

- `scorecard.json` validates against
  `experiments/trading-strategy-eval/scorecard-schema.json`.
- Registry: `strategy-registry.json` → `strategies[id=sector-mom12]`
  (registered / holdout / pit_sector_check / basket_oracle blocks).
- Numbers trace to `sector-basket-scorecard.json` (same dir) emitted
  by `score_sector_basket.py`; reproduce on tony-dell:
  `python3 score_sector_basket.py --repo ~/CascadeProjects/chaba
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data
  --out <outdir>` (needs `set_pit_stocks/` price panel — absent from
  sparse worktrees).
