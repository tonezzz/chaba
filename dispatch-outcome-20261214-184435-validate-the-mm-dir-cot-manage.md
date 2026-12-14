# Dispatch outcome — gold-cot-mm-dir-signal

**Verdict: REJECT.** The mm_dir (COT managed-money net-direction) next-week
gold signal does not survive honest validation on any of the four required
axes.

## What was done

- Located the gitignored data on con01 (`cot_gc.csv`, `gld_flows.csv`,
  `xau_usd.csv`, `usd_thb/eur`, `scored_window.json`; coverage through
  2026-12-08/10/11, matching the parent backtest), built a venv, and wrote
  `experiments/gold-thb-usd-causality/validate_mm_dir.py` which reproduces
  the flow_eval frame via `score_window.py`'s loaders and runs all four
  checks. Output: `data/mm_dir_validation.json` (gitignored).

## Findings

- **(a) Multiple testing:** enumerated every test emitted by
  `flow_eval.py` + `score_window.py` = **25 tests** (6 flow_eval quintile
  tests, 16 score_window binomial tests, 3 mm_dir variants added here).
  Headline p=0.0198 → Bonferroni p≈1.0, BH q=0.49. Fails correction.
  Deeper: the daily frame's n≈5,447 is inflated — mm_dir is constant
  within ~4-day COT blocks and fwd5 windows overlap; the non-overlapping
  per-report test (n=1,065) gives spread +0.088%/wk, **p=0.46**.
- **(b) Subperiods:** 2011–2016 p=0.048 (spread +0.198%/wk), 2017–2021
  p=0.53 (+0.050%), 2022–2026 p=0.17 (+0.144%). One regime (the
  2011–2013 gold bear), not a stable effect.
- **(c) Interaction:** not redundant with cotgate — mm_dir correlates
  +0.30 with pctile *level* and carries direction-of-change info. But the
  contrast survives only in the non-extreme/low-pctile corner
  (+0.180%/wk, p=0.0078 — itself post-hoc and still fails correction);
  within cotgate-extreme days it is exactly zero (p=0.88).
- **(d) Capacity:** costs are irrelevant (~0.2–0.4 turnover/week), but the
  best rule (long only when mm_dir=−1, ~50% exposure) earns +4.85%/yr
  gross vs +5.49%/yr for buy-and-hold — lower vol, not alpha. The
  long/short spread version is worse than baseline (Sharpe 0.27 vs 0.35).

## Deliverables

- `docs/reports/2026-12-14-mm-dir-signal-validation.md` — full report.
- `docs/reports/2026-12-14-gold-flow-backtest.md` — mm_dir verdict
  updated to REJECTED with pointer.
- `experiments/gold-thb-usd-causality/validate_mm_dir.py` — committed,
  reproducible (`.venv/bin/python validate_mm_dir.py`).

Commit: `fc8b58e9074` on `dispatch/20261214-184435-validate-the-mm-dir-cot-manage`.

## Verify

```
cd experiments/gold-thb-usd-causality && .venv/bin/python validate_mm_dir.py
# compare data/mm_dir_validation.json tables to the report
```

lessons:
- flow_eval-style "one real signal" claims need the effective-n check first: ffilled weekly flags + overlapping 5-day forward windows inflated n ~5x; the per-report non-overlapping test killed the p-value before corrections even mattered.
- Gitignored experiment CSVs are not in dispatch worktrees — on con01 the only complete copy was a prior dispatch worktree (`dispatch-wt-20261213-173652-.../data/`); check sibling worktrees before declaring data missing.
- `scored_window.json` nests variant blocks under `flow_variants`/`sentiment` dicts — walk the JSON recursively when counting emitted p-values.
