# SET 52w-high momentum — forward paper ledger

**Date:** 2026-12-19 · **Card:** `lab-set-52w-high-paper` (OPS-2688)
**Parent:** `lab-anomaly-survivor-validation` gauntlet, survivor **H2** —
the only PROMOTE-TO-PAPER of the 6-anomaly gauntlet
(`docs/reports/anomaly-survivor-validation-2026-12-19.md`)
**Script:** `experiments/gold-thb-usd-causality/live/set_52whigh_paper.py`
**Job:** `set-52whigh-paper` (tony_dell, daily 08:30, `condition_path`-
gated until merge — `docs/ssot/infrastructure/ssot.jobs.yml`)
**Ledgers:** `~/set-eval/paper/ledger_{oos,oos-liq10m}_near52w.csv` +
`summary_*_near52w.json` (production, post-merge); dispatch-verified
copies + backtest ledgers in `docs/reports/set-52whigh-paper-2026-12-19/`

## What is being tracked

George-Hwang nearness-to-52w-high momentum on the survivorship-free
SET PIT universe (`set_pit_stocks_tr/`, ~290 names incl. delisted,
TR-adjusted):

- **score** = `tr_close / rolling(252td, min_periods=200).max − 1`,
  computed on raw `tr_close` reindexed to the SET calendar **without**
  ffill (the gauntlet's `sw.load_panel` P panel — suspensions stay
  NaN gaps, not fabricated flat prices)
- **eligible** = listed (first TR date ≤ d) AND live (last TR date
  within 45 calendar days) AND ≥126 TR obs history AND finite score;
  single-day |ret| > 0.35 scrubbed at load (mfs convention). The
  card's "listed ≥1y" is realized de-facto by the 252d/200-min rolling
  max (~10-month warmup) plus the 126-obs floor — identical to the
  gauntlet's `base_elig`, which is what produced the numbers being
  tracked.
- **pick** = top decile = `ceil(0.10 × n_eligible)` highest score, EW;
  month-end close rebalance; a rebalance requires ≥100 scored names
  (gauntlet `MIN_ELIG`).
- **cost** = 0.35%/side × Σ|Δw| (~0.70% RT); delisted names freeze at
  last TR price until the next rebalance drops them.
- **bench** = SET index close (gauntlet/sweep convention — price
  index; dividend drag on the bench slightly *flatters* the stock
  basket, conservative).

**Engine:** `microstructure_factor_study.py` imported verbatim
(`load_universe`, `simulate_np`, `all_metrics`) — the same engine the
gauntlet and lowvol paper used, so convention drift is impossible by
construction. Score masking replicates `anomaly_survivor_gauntlet.py`
`score_panels()['H2_near52w']` + the `lowvol_implementability.py`
63d-median-turnover floor.

## Two variants, side by side

| tag | variant | entry picks (2026-11-30) | eligible at entry |
|---|---|---|---|
| `oos` | unfloored top-decile | 23 names | 223 |
| `oos-liq10m` | + 10M THB/day floor (63d median turnover) | 12 names | 118 |

The floored basket is a strict subset of the unfloored one (all 12
floored names appear in the 23-name unfloored book). Entry pick is
PIT-identical to the backtest's last *completed* month-end rebalance;
forward marking accrues from 2026-12-01. Rebalances fire only at
completed month-ends (`true_month_ends`) — the still-open month never
triggers, so there is no daily churn; the December rebalance
materializes on the first run after January data lands.

## Backtest verification (whole-history recompute, 2001-10 → 2026-12-18)

| variant | excess vs SET | strat CAGR | Sharpe | maxDD | turnover/reb | median picks | rebalances |
|---|---|---|---|---|---|---|---|
| unfloored | **+12,808pp** | 22.9% | 1.31 | −48.0% | 1.10 | 21 | 285 (from 2003-03) |
| 10M-floored | **+1,909pp** | 14.2% | 0.76 | −55.2% | 1.20 | 14 | 199 (from 2003-10) |
| *gauntlet reference* | *+12,802pp / +1,999pp* | *22.9% / —* | *1.31 / —* | *−48.6% / —* | *1.10 / —* | *~21 / ~14* | — |

Unfloored reproduces the gauntlet to +6pp (0.05%) — conventions
confirmed. The floored variant lands at +1,909pp vs the gauntlet's
+1,999pp (−90pp, ~4.5% relative): residual delta is the open-month
rebalance convention (the gauntlet's `month_end_dates` counted the
partial 2026-12-18 month-end as a rebalance; `true_month_ends`
correctly excludes it — the right convention for a forward job) plus
TR-panel data vintage between the shared tier mirror and the gauntlet
host. Direction and magnitude confirmed; treat +1,909pp as the
forward baseline on tier data.

### Era splits (OPS-0133 convention, excess vs SET)

| variant | E1 2001-10→2010 | E2 2011→2018 | E3 2019→end |
|---|---|---|---|
| unfloored | **+1,203pp** (CAGR 41.7%, Sh 1.91) | +291pp (20.4%, 1.25) | +109pp (9.2%, 0.66) |
| 10M-floored | +113pp (15.2%, 0.70) | +280pp (20.1%, 1.11) | +89pp (7.8%, 0.52) |

All three eras positive for both variants, with the gauntlet's era
decay intact — and note the floored book's E1 is nearly flat
(+113pp): the thin-name edge is heavily concentrated in the early
era, exactly the honest caveat the paper ledger exists to arbitrate.

## Forward marks (first 12 sessions, 2026-11-30 → 2026-12-18)

| variant | strat | bench (SET) | excess | maxDD so far |
|---|---|---|---|---|
| unfloored | +0.71% | −2.00% | **+2.71pp** | −2.86% |
| 10M-floored | +0.22% | −2.00% | **+2.22pp** | −3.18% |

Too early to mean anything (n=12 sessions, one monthly holding
period), but both variants are tracking positive vs a falling index.
Watch-item already visible: the unfloored book swung ~1% in two
sessions mid-month (eq 1.0180 → 1.0071 over 12-15→12-18) — thin-name
volatility is the expected failure mode.

## Caveats (carried from the gauntlet, still live)

- The unfloored +12,808pp is a thin-name number: pick-turnover p10
  was 0.89M THB/day in the gauntlet; at 50M floor the edge ≈ +24pp.
  The floored ledger is the implementable expression; the unfloored
  ledger measures how much of the backtest edge was sub-10M names.
- Era decay is real (E3 ≈ +4pp/yr unfloored, +3pp/yr floored) —
  momentum crashes are the known failure mode; maxDD −48%/−55%
  historically.
- 22.9%/14.2% CAGRs will not survive contact with real spreads on
  the thin tail — this ledger is mark-only (close-to-close TR, 0.35%/side
  flat cost, no market-impact or borrow realism beyond the turnover
  floor).
- Bench is the SET *price* index — dividend drag flatters the stock
  basket slightly (conservative direction for the claim).
- MONITOR sibling H1b (21d momentum, same family, weaker — fails the
  50M floor) is not tracked here; the register entry
  `set-52w-high-momentum` carries it.

## Job wiring

`set-52whigh-paper` — tony_dell, daily 08:30 (+5min jitter,
persistent), 15m timeout, `emit_run`. Exec: rebuild
`data/set_pit_stocks_tr` via `build_total_return.py` (same invocation
as `set-lowvol-paper`/`set-ord100-paper` — TR panel must be fresh or
the ledger marks stale prices), then two whole-history recomputes:
`--tag oos` and `--tag oos-liq10m --liq-floor 10`, both
`--from 2026-11-30`. `condition_path` gates the unit until
`live/set_52whigh_paper.py` lands via merge → chaba-repo-sync
(pre-merge install pattern: timer activates on install, service
skips until the script exists). Rendered units committed at
`systemd/generated/tony_dell/set-52whigh-paper.{service,timer}`.
Routine install goes through `ansible/playbooks/jobs-units-converge.yml`
post-merge — **the timer is not active yet**; first production marks
land the morning after merge+sync.

## Files

- `experiments/gold-thb-usd-causality/live/set_52whigh_paper.py` — tracker
- `docs/ssot/infrastructure/ssot.jobs.yml` — `set-52whigh-paper` entry
- `systemd/generated/tony_dell/set-52whigh-paper.{service,timer}` — rendered
- `docs/reports/set-52whigh-paper-2026-12-19/` — ledgers + summaries
  (forward `oos`/`oos-liq10m` + backtest `bt-unfloored`/`bt-liq10m`)
- `docs/ssot/idea-register.yml` — `set-52w-high-momentum` finding +
  promotion gate
