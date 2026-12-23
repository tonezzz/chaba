# SET trading strategy — Phase A/B refresh + OOS status (2026-12-19)

Card: `set-trading-strategy` (OPS-2222). Dispatch `25691219-015832`.
Prior phases landed 2026-12-12; this pass re-ran the index backtest on
data through 2026-12-17 and collected the live OOS paper state.

## Phase A — index-family backtest (refreshed)

`research/set_backtest.py`, 6 indices × 8 variants, 0.15%/side,
next-day-fill convention (`--fill next-open` verified 12-13 not to
flatter results). Results JSON: `data/set_backtest_results.json`
(gitignored, live checkout).

Windows: `full` = all history, `y10` = last ~10y, `cov` = sentiment
coverage 2021-01 → 2026-12-17.

| index | best timing variant (y10) | y10 ret / sharpe | buy-hold y10 | verdict |
|---|---|---|---|---|
| MAI | D_dual_mom | +49.5% / 0.50 | −66.2% | **only real edge** |
| set | D_dual_mom / F_sentgate | +10.2% / 0.12 (D full) | −5.4% y10, +217% full | no edge |
| set50 | F_dual_mom_sentgate | +10.2% / 0.12 | +3.3% full | no edge |
| set100 | F_dual_mom_sentgate | +18.4% / 0.21 | −1.7% full | no edge |
| sethd | D_dual_mom | +21.5% / 0.24 | +30.0% full | no edge |
| tdex-set50 | D_dual_mom | +10.4% / 0.12 | +3.3% full | no edge |

MAI detail (the deployed OOS instrument):

- full 2002→2026: D +75.1% / sharpe 0.40 / maxdd −20.9% vs buy-hold +109.4%
- y10: D +49.5% / 0.50 / −20.9% vs buy-hold −66.2%
- cov 2021+: D +60.3% / 0.86 / −20.9% vs buy-hold −39.8%

Read: MAI dual-mom's edge is largely defensive — MAI has been in a
secular bear for ~10y and the strategy sits flat through it. Still a
real edge vs buy-hold, and it is the strategy under OOS test.

Families that failed everywhere: B_mean_revert (−79.7% full on MAI,
negative on every index full-history), C_gold_analog (actively harmful
on SET — the THB-state pattern was gold-specific), H_sent_solo
(−31% to −41% everywhere). Sentiment gate F ≈ D or slightly worse;
no help.

## Phase B — OOS paper state (as of 2026-12-18 run)

Timers live on tony-dell, all fired 2026-12-18:
`set-paper-trade.timer` 07:15, `set-stock-screen.timer` 07:24,
`set-factor-paper.timer` 07:32. Ledgers in `~/set-eval/paper/`.

**MAI dual-mom OOS** (`ledger_oos.csv`, window from 2026-12-12):
3 rows — 12-14, 12-15, 12-17. Position **FLAT** the whole window.
Entry needs mom6m>0 AND thb_mom6m<0; observed mom6m ≈ −4.0→−4.7%,
thb_mom6m ≈ +3.2→+3.7% — neither leg met. MTF overlay score −6.5
(4 voters, deeply bearish) — consistent with staying flat.
Same-window buy-hold MAI: −0.6%. Flat ≈ flat-outperformance so far,
but 3 days is not evidence either way.

**Factor-paper OOS** (`ledger_oos_mom6.csv`, `ledger_oos-liqgate_mom6.csv`):
initialized, 3 rows, `n_hold=0` — correctly flat until first
month-end rebalance (expected ~end-Dec). Bench SET50 −0.98% same window.

**Stock screen** (`data/set50_stock_screen.json`, 2026-12-17):
SET50 index 979.0 below SMA200 (1021.4), r5 −2.1%. **22 names in
BUY_ZONE** (vs 14 on 12-12) led by BANPU (mom6 +111%, pos52 0.72,
dd_high −20%) — consistent with Tony's live BANPU position being the
top momentum name.

Insample references (unchanged): dual-mom +75.1%/sharpe 0.63/
maxdd −20.9% vs MAI BH −68.1%; mom6 stock basket +27.7%/0.22 vs
SET50 +23.2% — but per 12-13 liquidity disentangle that selection
edge is a neglect/illiquidity premium in ~20M THB/day names, not
momentum per se, and is owned by the evaluation-program card
(BEN-2373, done 12-18) going forward.

## Phase C — execution rail status

The "which broker/instrument" open ask is **already resolved in
practice**: Tony holds a live SET account at **TNS Trade**
(SETtrade settlement-alert sync, account 01-203979-0, daily
`settrade-email-sync.timer`). Live positions per 2026-08-31 statement
+ fill sync (`~/set-eval/set_positions_live.json`, refreshed
2026-12-18): BANPU 12,199sh (~฿149k), BLISS 71,018sh (~฿10k),
WIN 100sh — ≈฿159k total. Last observed trade 2025-10-14.
Instrument direction confirmed 12-12: SET50 constituent stocks, not
the index or an ETF wrapper.

Remaining gate per spec: **edge proven**. Index timing: only MAI
dual-mom shows edge and it is under OOS accumulation (3 days in,
flat). Stock-selection edge exists insample but is capacity-thin and
owned by the program card's ledgers. Real-money action stays
Tony-gated; nothing here changes that.

## Verdict

- Phase A: complete, refreshed — no new edge; MAI dual-mom remains the
  single survivor.
- Phase B: infrastructure healthy, OOS accumulating on schedule;
  first meaningful read needs weeks, first factor rebalance ~month-end.
- Phase C: broker/instrument question answered (TNS Trade, stocks);
  execution still gated on OOS evidence + Tony's call.
