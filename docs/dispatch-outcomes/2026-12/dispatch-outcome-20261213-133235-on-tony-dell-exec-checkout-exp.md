# Dispatch outcome — set-factor-paper-liqgate (OPS-2284)

Date: 2026-12-13 · Host: con01 worktree (target data/units on tony-dell via m2m ssh) · Branch: dispatch/20261213-133235-on-tony-dell-exec-checkout-exp · Commit: 6baf2d951fe (not pushed)

## What changed

- `experiments/gold-thb-usd-causality/live/set_factor_paper.py` — new `--min-turnover THB/day` option. CSV schema checked on live data: `date,open,high,low,close,volume` (no turnover column; volume = shares), so daily turnover = `close*volume`. Gate panel `L` = `rolling(252, min_periods=126).median()` per stock on native trading days, ffilled to the bench calendar — the exact convention from `research/liquidity_premium_test.py` (the OPS-2277/OPS-2283 disentangle work). Applied at rebalance selection only; the trailing window ends at the rebalance date (point-in-time, no lookahead); names with NaN turnover history are ineligible. Empty pick set now holds cash instead of dividing by zero.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `set-factor-paper` job (existing daily 07:30 timer, no new unit) gains a third invocation: `--tag oos-liqgate --min-turnover 50000000` → `~/set-eval/paper/ledger_oos-liqgate_mom6.csv` + `summary_oos-liqgate_mom6.json`. Note updated.
- `systemd/generated/tony_dell/set-factor-paper.service` — re-rendered via `scripts/render-jobs.py --host tony_dell` (committed manifest now carries the new ExecStart). `docs/ssot/generated/jobs.*.yml` verified unchanged (schedule-only catalog).
- `docs/ssot/jobs/experiments/2026-12-13-set-factor-paper-liqgate.yml` — trail doc with verification + followups.

## Verification (run on tony-dell live checkout, script copied to /tmp, outputs to /tmp — live ledgers untouched)

- Ungated insample regression: `+183.28% / sharpe 0.58 / maxdd -39.42%` — reproduces the published number exactly.
- Gated insample (`--min-turnover 50000000`): `+117.69% / sharpe 0.46 / maxdd -39.42%` — between ungated and the OPS-2277 *static*-floor bound (+56.4%), as expected: a point-in-time gate re-admits names once trailing turnover recovers, where the static floor excluded them forever.
- PIT spot-check: KBANK L @2020-02-28 = 1195.5M THB/day, identical to a manual trailing-252d median of close*volume.
- OOS gated run: correctly prints "no rows >= --from yet" (stock data ends 2026-12-11; OOS starts 2026-12-12; first rows land with Monday's data refresh).
- Current gate state: all 51 SET50 names have trailing median turnover ≥ 76.5M THB/day — the 50M floor does not bind today; the ledger is forward insurance (and would matter for `--stocks set100_stocks`).

## Result / first-month ledger state (reported on set-trading-strategy)

Both OOS ledgers (raw `oos` + new `oos-liqgate`) are initialized but empty until Monday 2026-12-14's 07:30 run; flat until the first month-end rebalance that is a trading day (2026-12-31 is not one). Gate currently non-binding on SET50.

## Post-merge activation (required for the gated ledger to emit)

The installed unit on tony-dell still carries the old ExecStart. After merge + `chaba-repo-sync` pulls the exec checkout, run ON tony-dell:
`scripts/render-jobs.py --host tony_dell --ids set-factor-paper --install`
(or the jobs-units-converge playbook). Until then the daily job runs ungated only — no failure.

## How to verify

- `python3 -m py_compile experiments/gold-thb-usd-causality/live/set_factor_paper.py`
- On tony-dell: `cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality && .venv/bin/python live/set_factor_paper.py --score mom6 --from 2016-01-01 --tag insample-gatecheck --min-turnover 50000000 --out /tmp/x` → expect ~+117.7%.
- After activation: `tail ~/set-eval/paper/cron.log` shows the oos-liqgate run; `ledger_oos-liqgate_mom6.csv` appears once data ≥ 2026-12-12 exists.

lessons:
- Dispatch worktrees on con01 have no `experiments/gold-thb-usd-causality/data/set50_stocks` — the live stock CSVs only exist on tony-dell's exec checkout; reach them via `ssh tony-dell-m2m` and run with that checkout's `.venv/bin/python`, passing `--data data` explicitly (script ROOT resolves from `__file__`, so a /tmp copy needs `--data`).
- `live/set_factor_paper.py` default `--data`/`--out` are relative to the script location and `$HOME/set-eval/paper`; copying the script elsewhere silently breaks defaults — always pass `--data`/`--out` for verification runs.
- ssot.jobs.yml exec changes do NOT reach live units by repo-sync alone — units embed rendered ExecStart; post-merge needs `render-jobs.py --host <h> --ids <job> --install` on the target host (or jobs-units-converge / deploy-window).
- The month-end rebalance quirk (`resample("ME").last()` yields calendar month-ends; only ~2/3 are trading days) means "month-end" rebalances skip months — 2026-12-31 is not a trading day, so the first gated-ledger rebalance lands later.
