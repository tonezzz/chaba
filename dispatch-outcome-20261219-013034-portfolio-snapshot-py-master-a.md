# Dispatch outcome — fund-index-trend-rule-eval (OPS-2417)

## What was done

Evaluated whether `portfolio_snapshot.py`'s invented v1 trend rules —
and 6 canonical trend variants — beat buy-and-hold on the 8 series the
morning brief covers, in-sample, net of plausible costs.

- Located data on tony-dell lab dir (`k-*.csv`, `tdex-set50.csv`,
  `set.csv`, `set50.csv`, `mai.csv`); scp'd into the worktree's
  gitignored `experiments/gold-thb-usd-causality/data/`.
- Wrote `experiments/gold-thb-usd-causality/eval_portfolio_trend.py`
  (eval_mtf/paper_trade pattern: long/flat, close-signal → next-day
  return, half-RT per flip, B&H benchmark) and ran it over full history
  per series plus a last-5y robustness slice.
- Measured real fund costs from the CSVs' offer/bid columns: K-FA/
  K-TR/K-FX ~0.1bps RT (frictionless), **K-WP ~50bps front-end load** —
  overrode its cost grid accordingly.

## Result (net @ hi cost vs B&H net)

| asset | B&H net% | verdict |
|---|---|---|
| K-FA | +103.7 | FLAT — all rules lose |
| K-WP | −0.7 | WEAK YES — dualma/tsmom12/sma200 only, 5.3y window |
| K-TR | +38.8 | FLAT — money-market, nothing to time |
| K-FX | +5.0 | MARGINAL — v1/tsmom12 +1.8pp/7y, inconsistent |
| TDX | +57.5 | YES in-sample — 5/7 rules beat, DD −33% vs −58% |
| SET | +188.5 | YES in-sample — 5/7 rules beat |
| S50 | +411.4 | MIXED — all lose full-sample, v1/sma50 win last-5y |
| MAI | +106.4 | YES in-sample (extreme outlier, no liquid ETF) |

v1-flat-dn (the actual brief rule): beats B&H on K-FX/TDX/SET/MAI,
loses on K-FA/K-WP/S50, ties K-TR. Funds = confirmed trend-state
display; indices = genuine in-sample edge via drawdown avoidance that
also holds in the recent bear — but invented params, in-sample only.

## Deliverables (commit 350c16955e2 on dispatch branch)

- `docs/reports/fund-index-trend-rule-eval-2026-12-19.md` — full report
- `docs/ssot/jobs/trading/2026-12-19-fund-index-trend-rule-eval.yml` —
  decision record
- `experiments/gold-thb-usd-causality/eval_portfolio_trend.py` +
  `eval_portfolio_trend_results.csv` — harness + results

## How to verify

```
uv run --no-project --with pandas --with numpy \
    python experiments/gold-thb-usd-causality/eval_portfolio_trend.py
```

(needs the gitignored data/ CSVs — scp from
`tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`)

## Notes

- No `pipeline: ci` on the card — skipped card-pipeline.
- No k-gold fund CSV exists in the lab dir; the brief's GOLD line is
  the separate YLG-ledger path, so the card's "confirm with Tony"
  was moot — noted in report + card comms.
- No board request raised; no answers.jsonl pending.

lessons:
- KAsset fund CSVs carry offer/bid columns — measure the real spread
  before assuming the card's cost range (K-WP had a hidden ~50bps
  front-end load; the other three funds are ~0.1bps frictionless).
- scp brace-expansion fails for multi-file pulls from tony-dell — loop
  files individually.
- System python3 on tony-omen has no pandas; use
  `uv run --no-project --with pandas --with numpy` (same as eval_mtf.py).
