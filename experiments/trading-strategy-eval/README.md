# Trading Strategy Evaluation Program — slice 1

Machine-readable registry and first unified scorecards for the Wave 1 Gods
approved by Tony on 2026-12-14.

Canonical review brief: `Reports:Trading-Strategy-Evaluation-Program` on the
member wiki. Implementation card: `trading-strategy-evaluation-program` /
BEN-2373.

## Files

- `strategy-registry.json` — exact Wave 1 strategy definitions, universe,
  costs, horizons, caveats, and deferred Gods.
- `scorecard-schema.json` — JSON Schema for the unified scorecard artifact.
- `score_wave1.py` — reproducible scorer using the existing SET daily-data
  conventions from `research/liquidity_premium_test.py` and
  `live/set_paper_trade.py`.

## Run

The SET stock CSVs are intentionally gitignored. In a fresh worktree rebuild
them first:

```bash
python3 experiments/gold-thb-usd-causality/live/fetch_set50_stocks.py
python3 experiments/gold-thb-usd-causality/live/fetch_set100_stocks.py
```

Then score using the gold-lab venv (pandas/numpy; no PyYAML dependency):

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/score_wave1.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval
```

Outputs:

- `wave1-scorecards.json` — machine-readable unified scorecard
- `wave1-scorecards.md` — human review summary
- `ledger_<strategy>_<universe>.csv` — daily equity ledgers for basket Gods
- `ledger_mai-dual-momentum.csv` — daily MAI ledger

## Interpretation guardrails

- Current SET stock universes suffer survivorship bias: current constituents
  only, delisted losers absent. Treat absolute basket returns as upper bounds.
- Basket entries use the existing month-end close convention: rebalance at
  month-end close, earn from the next trading day, cost as portfolio turnover.
- MAI dual-momentum is signal-quality evidence only because MAI index is not
  directly tradable.
- These are baseline scorecards, not promotion decisions. Forward OOS and
  Oracle replay are later slices.
