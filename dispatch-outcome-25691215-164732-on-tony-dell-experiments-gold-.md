# Dispatch outcome — edge-exhaust-gold-regime-map (OPS-2541)

## What changed

- `experiments/gold-thb-usd-causality/regime_map.py` (new) — committed reproducer:
  replays `live/paper_trade.py run()` 2015-06-01→present with `live/mtf.py`
  features, buckets daily P&L by lagged `mtf_score` / per-TF states /
  `thb_state` / `r5_xau` quintile / `vol5` tercile / DXY-50dma regime,
  episode table, per-year matrix, variant grid (incl. inverted-MTF),
  OOS-ledger cross-check. Data dirs env-overridable (`GOLD_LAB`, `GOLD_EV`).
- `experiments/gold-thb-usd-causality/eval_mtf.py` — added 7 inverted-MTF
  variants (`neg` flag flips `mtf_score` before gating) to the standard grid.
- `docs/reports/edge-exhaust/gold-regime-map-2026-12-15.{md,json}` — the
  formalized regime map + full numbers (committed).
- Follow-up card filed via board-api: `gold-sell-side-mtf-cap-oos`
  (OPS-2572) — promote sell-side-bounded variant to daily OOS tracking.

## Result / verdict

**The gold edge is instrument-level mean-reversion harvested by a
long-biased strategy — not tradeable MTF-conditioning alpha.** Three
findings, all verified against live data through 2026-12-14:

1. **Accounting correction:** the first pass's `diff(mtm_thb)` metric is
   broken — FLAT rows carry the last realized pnl, so each BUY books a
   spurious `-pnl` reset. On proper wealth accounting (cum realized +
   open mark) baseline is **+9.38 THB/day** (not -0.2) and the reported
   per-TF "inversion" was an artifact (now monotone). The <=-2 score
   bucket still shows +17.2 THB/day — but buy-and-hold made +19.8 there;
   inside all 7 episodes (2015-12→2018-11, n=152d) strat==bh exactly.
   Excess vs bh is ≤0 at BOTH score extremes, positive only mid-range.
   `mtf_score<=2` last occurred 2019-06-21 — the "edge" regime is absent
   7.5 years.
2. **Inverted-MTF refuted:** buy-only-when-score-low variants produce
   1–2 round-trips and end FLAT (miss the whole bull); high-score buy
   gates are monotonically worse. eval_mtf.py confirms.
3. **Real defect is sell-side:** in the persistent >2 regime the strategy
   is systematically flat/USD-leg on the biggest up-days (277 FLAT days
   avg +70.5 THB/d forgone; 14 USD_LEG days +258.7 THB/d) → -5.7 THB/day
   vs bh. Only positive variant direction: cap sells when score high
   (`sell_max<=3` ≈ bh; `sm3-mh730` +43.5k vs bh +40.4k on 6 RTs — thin).
   OOS 42d ledgers (ms pinned +4.0, gold -0.19%/d) match: every invested
   variant has negative excess vs bh (-16 to -93 THB/d); only `oos-vol`
   positive (+105.8, sat out 87%).

## How to verify

```
GOLD_LAB=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
GOLD_EV=~/gold-eval/data \
python3 experiments/gold-thb-usd-causality/regime_map.py \
  --out /tmp/regime.json   # diff vs committed JSON
python3 experiments/gold-thb-usd-causality/eval_mtf.py   # inverted variants
```

Report: `docs/reports/edge-exhaust/gold-regime-map-2026-12-15.md`.
Card comms posted with the full finding summary.

lessons:
- `diff(mtm_thb)` on paper_trade ledgers is NOT daily P&L: FLAT rows carry the last realized pnl and BUY resets the mark — always rebuild wealth = cum CONVERT pnl + open-position mtm before bucketing (regime_map.py `add_wealth`).
- The first-pass "per-TF inversion" and "-0.2 THB/day baseline" were both artifacts of that metric; re-derive before trusting bucketed ledger stats.
- Dispatch worktree data CSVs (xau_usd/usd_thb/xau_usd_ohlc) can lag the live checkout by days — pt.LAB/pt.EV env overrides (GOLD_LAB/GOLD_EV) point regime_map.py at live data without dirtying the worktree.
- Joining mtf features onto OOS ledger CSVs needs `set_index("date")` first — RangeIndex join silently produces all-NaN mtf columns.
- `mtf_score` has been pinned >2 (currently +4.0) since 2019-06 — low-score regime buckets have zero overlap with vol5 coverage (2020-07+); conditioning analyses must check regime×coverage overlap before trusting empty cells.
