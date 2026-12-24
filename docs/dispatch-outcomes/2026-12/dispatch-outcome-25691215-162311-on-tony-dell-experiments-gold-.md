# Dispatch outcome — edge-exhaust-mai-dual-mom (OPS-2536)

## What was done

Deep edge-exhaustion eval of the MAI dual-momentum rule
(`experiments/gold-thb-usd-causality`, live rule in
`live/set_paper_trade.py`) on tony-dell. All six spec tasks completed.

## Results

1. **Reproduction: EXACT.** Faithful in-memory port reproduces
   `~/set-eval/paper/summary_insample.json` field-for-field (+75.09%,
   Sharpe 0.63, maxDD -20.9%, 54 RT, BH -67.94%) and all 108 trade events
   in `trades_insample.json`. **Delta found:** the earlier external
   re-implementation (+97%/10 trades) added a `px>=sma200` ENTRY gate the
   live rule never had (verified vs `research/set_backtest.py`
   `D_dual_mom` — identical no-gate semantics). 50/54 canonical entries
   occur below sma200. Gated variant = 5 RT/10 events/+97.3%/Sharpe 0.76 —
   a different unregistered strategy; filed as **OPS-2567** (backlog).
2. **Param grid (96 cells):** Sharpe -0.89→+0.77; canonical at 95.8th
   pct. Small plateau: sma150≈200 (0.68/0.63), mom189 holds 0.50,
   THB filter adds +0.23 Sharpe (on 0.63 vs off 0.40), survives 0.30%/side
   cost (+48.9%/0.45). mom63 (0.03) and no-exit (-0.45) collapse — edge
   needs the structure, not a spike.
3. **Eras:** 2015-19 -0.5%, 2020-23 +93.0%, 2024-now -8.8% vs buy-hold
   -52.8%/+32.9%/-50.0%. Log-P&L shares -0.9%/+117%/-16.5%. THB-weak
   regime carries 74.2% of P&L; vol split ~even. 2024+ is mildly
   negative (12 RT, 17% win), not flat — but massively defensive vs BH.
4. **Purged WFO** (trailing-5y select over mom×sma×thb, cost fixed at
   canonical): stitched OOS 2021→2026-12 = +53.25%/Sharpe 0.80/-24.9%/9 RT
   vs fixed canonical +62.18%/0.92/-20.9% same window. Canonical params
   never selected; selections churn and produce **zero trades 2023→2026**
   — stitched result is essentially one 2021-22 position. Selection
   overfit demonstrated.
5. **DSR:** recomputed on session equity — SR 0.626, T=2805, skew -1.32,
   kurt 24.1 (matches census). Fails at every N: DSR 0.13 @ N=1000
   (needs ~1.51), 0.43 @ N=50; PSR vs zero 0.979. Census N≈1,005 variants.
6. **Verdict: needs-more-OOS.** Real relative-performance edge (beat BH
   every era) but crisis-alpha/defense profile, one-era profit,
   statistically indistinguishable from best-of-N noise, WFO doesn't
   validate param selection. Forward OOS book (`tag=oos`, live since
   2026-12-12) is the arbiter — revisit after ~6-12 months.

## Deliverables (committed on dispatch branch)

- `docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.md` — full report
- `docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.json` — machine-readable
  (reproduction, 96-cell grid, eras, regimes, WFO, DSR)
- `docs/reports/edge-exhaust/mai-dual-mom-2026-12-15-grid.csv` — grid surface
- `experiments/gold-thb-usd-causality/research/mai_dual_mom_edge_exhaust.py`
  — reproducible analysis (faithful port + all tasks)

## How to verify

```bash
cd experiments/gold-thb-usd-causality
# data/mai.csv is gitignored — copy from exec checkout
# ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  research/mai_dual_mom_edge_exhaust.py \
  --out ../../docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.json
```

`summary_field_diffs: {}` and `trades_exact_match: true` in the JSON prove
the reproduction. `~/set-eval/paper/*` was only read, never written.
`usd_thb.csv` (tracked) restored to HEAD after analysis — the exec
checkout carries the +1 fresher row through the normal data flow.

## Notes

- Card comms posted at start and (final) end via board-api.
- No `pipeline: ci` on the card — skipped.
- Follow-up card OPS-2567 filed for the gated variant.

lessons:
- `usd_thb.csv` in experiments/gold-thb-usd-causality/data/ is TRACKED in git (only mai.csv is gitignored) — check-ignore each file before copying exec-checkout data into a worktree.
- The MAI dual-mom live rule has NO entry-vs-SMA200 gate; an external re-implementation that adds px>=sma200 at entry produces a different strategy (+97%/5RT) that looks better in-sample — always diff against live/set_paper_trade.py + research/set_backtest.py before trusting variant numbers.
- Including transaction cost in walk-forward parameter selection is degenerate — lower cost always wins mechanically; hold cost fixed at the live assumption and select only strategy params.
- argparse Namespace `a` gets clobbered by `for a,b,name in ...` loops — rename loop vars (bit me once).
