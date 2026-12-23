# Dispatch outcome — set-trading-strategy (OPS-2222)

## What I found

This card was stall-reaped to backlog on 2026-12-15 and re-dispatched by
the overnight wave-56 dispatcher. All spec phases were already built on
2026-12-12 and merged; this pass verified state, refreshed the backtest
on newer data, and collected the live OOS picture.

- **Phase A (backtest):** re-ran `research/set_backtest.py` on tony-dell
  live data through 2026-12-17 (results → gitignored
  `data/set_backtest_results.json`). No new edge. MAI `D_dual_mom`
  remains the only survivor: y10 +49.5%/sharpe 0.50 vs buy-hold −66.2%;
  2021+ covered window +60.3%/sharpe 0.86 vs −39.8%. Mean-reversion,
  gold-analog, and sentiment variants confirmed dead on every index.
- **Phase OOS (Phase B):** all three timers healthy (last fire
  2026-12-18). MAI dual-mom OOS ledger has 3 rows (12-14/15/17), FLAT
  throughout — entry conditions unmet (mom6m ≈ −4%, thb_mom6m ≈ +3%),
  MTF score −6.5. Factor-paper OOS ledgers initialized, flat until
  first month-end rebalance. Stock screen 12-17: 22 BUY_ZONE names,
  BANPU top (mom6 +111%).
- **Phase C (execution):** the broker/instrument open ask is resolved
  in practice — Tony already holds a live **TNS Trade** account
  (01-203979-0) with BANPU/BLISS/WIN ≈ ฿159k, tracked daily by
  `settrade-email-sync.timer` → `~/set-eval/set_positions_live.json`.
  Direction confirmed 12-12: SET50 constituent stocks. Execution
  remains Tony-gated on OOS evidence; the stock-selection edge
  (liquidity/neglect premium) is owned by BEN-2373 going forward.

## What changed

- Commit `830a859da83` on `dispatch/25691219-015832-...`:
  `docs/reports/set-trading-strategy-oos-2026-12-19.md` — refreshed
  backtest tables, OOS ledger state, Phase C status, verdict.
- Card comms: initial progress note + final results summary posted via
  board-api. No card YAML edits, no requests raised (done-when met;
  execution decision stays Tony-gated per spec).
- `data/set_backtest_results.json` regenerated in the live checkout
  (gitignored, same as prior runs).

## How to verify

- Report: `docs/reports/set-trading-strategy-oos-2026-12-19.md`
- Backtest: `cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality && .venv/bin/python research/set_backtest.py`
- OOS ledgers: `~/set-eval/paper/ledger_oos*.csv`, `summary_oos*.json`
- Positions: `~/set-eval/set_positions_live.json`
- Timers: `systemctl --user list-timers | grep set-`

lessons:
- This card's spec was already satisfied by 12-12 work; re-dispatch after stall-reap means verify+report, not rebuild — check card comms before writing code.
- `set_backtest.py` console prints only y10+cov windows; the `full` window lives only in `data/set_backtest_results.json` — read the JSON for full-history numbers.
- Phase C "which broker" was already answered by infra: `settrade-email-sync` + `~/set-eval/set_positions_live.json` prove Tony trades SET stocks via TNS Trade — check `~/set-eval/` before treating broker choice as open.
