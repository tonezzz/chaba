# Dispatch outcome — vi-rank-pilot-300k-track

## What changed

Stage-1 live-pilot tracking infra for the pit:rank book (Tony directive
2026-12-15, ~300k THB, selection dated 2026-09-30 = the +47.0pp-excess
leg of `vi-th-pit-book-costv2-2026-12-15.json`):

- `docs/reports/vi-rank-pilot-ledger.json` (new) — holdings ledger, one
  row per each of the 21 names with `entry_date/sym/shares/price/cost/
  sector` (+ `target_weight`, `status`, `notes`). All rows
  `pending_fill`; Tony records actual broker fills. Sectors are SET
  codes from `docs/ssot/trading/groups.yaml` (BH=HELTH via phase-0
  scorecard). BLA carries the 2026-12-15 reject-verdict note;
  `verdicts_context` records the 16-watch/1-reject summary.
- `scripts/vi-rank-pilot.py` (new, stdlib-only) — three subcommands:
  - `status`: fill state, invested/cash, kill-bar streak.
  - `rebalance --sim <json> [--marks]`: diffs filled holdings vs the
    newest `pit:rank` selection → BUY/SELL/SELL* list, EW-of-NAV
    sliced to 100sh lots. This is the 2026-12-31 score-date mirror.
  - `report --sim <json> --marks <json> [--asof] [--out]`: quarterly
    pilot-vs-sim report — pilot NAV vs book-EW benchmark (EW of the
    same names, rebalanced at score dates) vs sim-implied path,
    tracking error, excess vs bench; appends to
    `ledger["quarterly_results"]` which is the kill-bar counter
    (2-3 consecutive bench-deficit quarters → dead, per spec).
- `docs/reports/vi-rank-pilot-marks.json` (new) — empty marks template
  `{"YYYY-MM-DD": {"SYM.BK": close}}`; operator-supplied so broker
  prices are ground truth (script does no price fetches).
- `docs/reports/vi-rank-pilot-2026-12-18.md` (new) — inception report:
  setup, benchmark definition (book-EW primary, SET secondary context
  only — NOT the sim's PIT-EW bench), pre-registered kill bar, sim
  reference tables (per-year + last 6 quarters), ledger table,
  rebalance runbook.
- `docs/ssot/jobs/trading/2026-12-18-vi-rank-pilot-track.yml` (new) —
  decision/runbook trail.

## Result / verification

- `python3 scripts/vi-rank-pilot.py status` → 0/21 filled, 300k cash.
- `report` unfilled path → wrote the inception md (verified content).
- `rebalance` + filled-path `report` exercised against synthetic
  ledger/marks in /tmp — buy/sell math, EW bench drift+rebalance, TE
  annualization, and `quarterly_results` append all behave (test
  artifacts were /tmp-only; the committed ledger is pristine).
- `py_compile` clean.

## Not done / needs Tony or a later run

- Actual fills: ledger awaits Tony's broker execution (~300k THB,
  lumpy weights expected — ADVANC/KBANK/BBL/BH/PTTEP/TISCO lots exceed
  the ~14.3k EW slice).
- Marks snapshots: add dates to `vi-rank-pilot-marks.json` (incl.
  `SET.BK` for secondary context) for NAV/benchmark math.
- 2026-12-31 rebalance: the PIT caches are gitignored and absent from
  this worktree — re-run `scripts/vi-th-pit-book.py` on the host that
  produced the 2026-12-15 run after quarter-end, then
  `vi-rank-pilot.py rebalance --sim <new.json>`.

lessons:
- The PIT book sim's data caches (experiments/gold-thb-usd-causality/data/set_pit_stocks, data/vi-backtest, data/vi-paper) are all gitignored — dispatch worktrees cannot re-run vi-th-pit-book.py; quarterly selection refreshes must happen on the sim host.
- Sector taxonomy for TH names already exists in docs/ssot/trading/groups.yaml (SET codes) — reuse it before inventing a sector map.
- Ledger+marks as committed JSON with an operator-filled template beats a script that fetches prices: broker-visible numbers stay ground truth and the tracker stays stdlib-only.
