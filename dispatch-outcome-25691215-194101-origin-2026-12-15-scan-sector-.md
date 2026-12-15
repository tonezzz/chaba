# Dispatch outcome — set-sector-momentum-dollar-neutral-long-0bda5d

Card: OPS-2602 — SET sector momentum dollar-neutral LS variant eval.

## What was done

- Staged gitignored lab data into the worktree from the live checkout
  (`experiments/gold-thb-usd-causality/data/`: `set.csv`,
  `set_pit_sectors.csv`, `set_pit_stocks/` 295 files;
  `set_constituents_pit.csv` was already tracked).
- New eval script `experiments/gold-thb-usd-causality/research/
  set_sector_ls.py` — reuses `set_sector_rotation.py` panels; builds
  dollar-neutral top/bottom-tercile LS at fine (27 groups) and coarse
  (8 groups) levels, monthly rebalance, all 4 momentum lookbacks, per-
  leg turnover with asymmetric cost scenarios (sym15, 15/45 short,
  flat30, flat50), regime-conditioned on SET trailing-6m at rebalance,
  plus gated equity curves with honest close/reopen turnover.
- Deliverables: `docs/reports/set-sector-ls-2026-12-15.md` + `.json`.
- Registered `sector-mom12-ls` in
  `experiments/trading-strategy-eval/strategy-registry.json`
  (status `candidate`, no paper_summary — not scored until wired) and
  added a finding to the `sector-rotation` idea in
  `docs/ssot/idea-register.yml`.

## Result

**Hypothesis rejected.** In down regimes (SET mom6 ≤ 0 — the current
FLAT state) the fine mom12 LS spread is −5.25%/yr gross (t=−0.76,
n=102) and negative net at every cost level. The FLAT verdict is NOT a
long-only-beta artifact; sector momentum crashes with the market.

**But LS gated is better risk-adjusted:** fine mom12 LS gated flat in
down regimes = +405.8% total, CAGR 8.53%, Sharpe 0.75, maxDD −25.8%
vs live LO gated ledger +358.3%, Sharpe 0.55, maxDD −44.1% (in-script
LO reconstruction reproduces the ledger: +358.7%/0.55 — methodology
validated). Survives 0.15/0.45 asymmetric short cost (Sharpe 0.65).
Up-regime spread +17.4%/yr gross survives even 50bps flat costs.

**Implementability caveat (binding):** Thai shorting is restricted to
the short-sale list; bottom-tercile sectors are exactly where borrow/
CFD coverage is worst. Honest output: spread exists only in up
regimes; gated LS is a better structure but the short leg needs a
CFD/total-return-swap or ETF-pair feasibility check before any paper
ledger. Follow-up card suggested in the report; incumbent LO
`sector-mom12` ledger unchanged.

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/set_sector_ls.py --from 2007-01-01 --out /tmp/ls-check
# compare /tmp/ls-check/set-sector-ls-2026-12-15.json to committed artifact
```

Needs the gitignored lab data (set.csv, set_pit_sectors.csv,
set_constituents_pit.csv, set_pit_stocks/) — present on tony-dell exec
checkout, staged into this worktree for the run.

lessons:
- Dispatch worktrees lack gitignored lab data; `cp -r` of
  `set_pit_stocks` + `set.csv` + `set_pit_sectors.csv` from
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`
  is enough for the sector evals (~57M, ~4 min runtime).
- `strategy-registry.json` is hand-formatted with mixed literal
  unicode and \u escapes — never json.dump round-trip it; insert new
  strategy blocks as literal text to avoid whole-file churn.
- Gated-flat equity must recompute turnover on the gated weight path
  (zero weights in flat months) or close/reopen costs are silently
  dropped — masked `where()` on net returns is not enough.
- The sector-mom12 spread is regime-dependent in BOTH directions:
  negative gross in SET-mom6-down months, so dollar-neutral LS does
  not rescue the FLAT gate — it only improves Sharpe/maxDD while gated.
