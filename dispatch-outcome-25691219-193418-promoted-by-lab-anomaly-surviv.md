# Dispatch outcome — lab-set-52w-high-paper (OPS-2688)

## What was delivered

Forward mark-only paper tracker for the gauntlet's only
PROMOTE-TO-PAPER survivor (H2 near-52w-high momentum), committed on
`dispatch/25691219-193418-promoted-by-lab-anomaly-surviv` as
`a2a3340ba6a` (14 files, +12,217):

- `experiments/gold-thb-usd-causality/live/set_52whigh_paper.py` —
  sibling to `set_lowvol_paper.py`. Reuses
  `microstructure_factor_study.py` verbatim (`load_universe`,
  `simulate_np`, `all_metrics`); score masking replicates
  `anomaly_survivor_gauntlet.py` `H2_near52w` exactly (raw tr_close /
  rolling-252d-max−1 on the non-ffilled bench calendar, listed &
  live-45d & hist≥126 eligibility, 0.35 scrub via `load_stock_csv`,
  ≥100 scored names per rebalance). Two variants: unfloored top-decile
  and 10M THB/day 63d-median-turnover floor. Bench = SET index.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `set-52whigh-paper`
  job (tony_dell, daily 08:30, condition_path pre-merge pattern,
  rebuilds `set_pit_stocks_tr` then runs both `--from 2026-11-30`
  variants) + rendered units
  `systemd/generated/tony_dell/set-52whigh-paper.{service,timer}`.
- `docs/reports/set-52whigh-paper-2026-12-19.md` + artifact dir —
  report, forward + backtest ledgers and summaries.
- `docs/ssot/idea-register.yml` — `set-52w-high-momentum` finding +
  pre-registered promotion gate (3–6mo checkpoint, revisit
  2027-03-19).

## Verification

- Backtest reproduces the gauntlet: unfloored **+12,808pp** excess vs
  SET (gauntlet +12,802; CAGR 22.9%, Sharpe 1.31, maxDD −48.0%,
  turnover 1.10/reb, 285 rebalances from 2003-03). Floored **+1,909pp**
  (gauntlet +1,999; delta = open-month rebalance convention —
  `true_month_ends` correctly excludes the partial Dec-2026 month-end
  the gauntlet counted — plus TR data vintage). All 3 OPS-0133 eras
  positive for both variants; floored E1 nearly flat (+113pp) —
  thin-name edge is early-era concentrated.
- Forward seed: entry at the 2026-11-30 completed month-end (PIT-
  identical to the backtest's last full rebalance), marking
  2026-12-01 → 2026-12-18. Unfloored 23 names (+0.71% vs bench −2.00%
  = +2.71pp), floored 12-name strict subset (+0.22% = +2.22pp).
- `render-jobs.py --check`: OK 553 jobs; YAML + SSOT pre-commit
  validation passed.

## Caveats / follow-ups

- The daily timer is NOT active yet — it installs post-merge via
  `jobs-units-converge.yml`; `condition_path` makes the service skip
  until `live/set_52whigh_paper.py` lands on the exec checkout via
  chaba-repo-sync. Production ledgers will appear at
  `~/set-eval/paper/ledger_{oos,oos-liq10m}_near52w.csv`.
- Pre-existing drift noticed (not mine, left untouched):
  `buyback-watch` job units render but were never committed —
  `systemd/generated/tony_dell/buyback-watch.*` sit untracked in this
  worktree.
- Card spec's "listed ≥1y" maps to the gauntlet's de-facto
  ~10-month warmup (rolling 252d/min_periods 200) + hist≥126 floor —
  documented in the script docstring and report.

lessons:
- Dispatch worktrees already contain a real `experiments/gold-thb-usd-causality/data/` dir — `ln -sfn` creates `data/data` inside it instead of replacing; pass `--data "$DATA_DIR/gold-thb-usd-causality/data"` directly instead.
- The shared tier lacks `yaml` in the gold venv — `anomaly_sweep.py` is unimportable there (it imports yaml); replicate its `load_panel` P-panel (raw tr_close reindexed, no ffill) with a light `usecols` second pass instead of importing it.
- `mfs.month_end_dates` counts the still-open month as a rebalance; `set_lowvol_paper.true_month_ends` is the correct forward-job convention — expect ~1 extra-rebalance delta vs gauntlet backtest numbers.
- `scripts/render-jobs.py --host tony_dell` rewrites ALL generated units — unrelated missing units (buyback-watch) appear as untracked noise; commit only your job's pair.
