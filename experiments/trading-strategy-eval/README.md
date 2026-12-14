# Trading Strategy Evaluation Program — slices 1–2

Machine-readable registry, first unified scorecards, and first Oracle replay
postprocessor for the Wave 1 Gods approved by Tony on 2026-12-14.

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
- `basket-position-schema.json` — contract for the per-position evidence
  layer: allocation lots, continuous economic episodes, and raw constituent
  path rows.
- `oracle_replay.py` — Oracle replay postprocessor over the generated ledgers.
  MAI round-trips use canonical underlying-price replay; basket strategies use
  canonical closed economic-position episodes chained across rebalances while
  the same ticker remains selected.
- `respec_liqgate_momentum.py` — one-off re-spec pass for the retired
  liquidity-gated momentum God: ungated mom6 plus alternative liquidity gates
  scored through the same basket engine and canonical position-episode
  Oracle. Outputs land in `docs/reports/trading-strategy-eval/respec-liqgate/`.
- `collect_set_intraday.py` — stdlib-only Yahoo intraday collector for
  ^SET.BK/^SET50.BK/TDEX.BK/SET50 constituents. It append/dedupes 5m/15m/1h
  bars so intraday history survives after Yahoo's trailing window expires.

## Run

The SET stock CSVs are intentionally gitignored. In a fresh worktree rebuild
them first:

```bash
python3 experiments/gold-thb-usd-causality/live/fetch_set50_stocks.py
python3 experiments/gold-thb-usd-causality/live/fetch_set100_stocks.py
```

Then score using any Python with pandas/numpy (no PyYAML dependency). On hosts
without the gold-lab venv checked out, `uv` is enough:

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/score_wave1.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval
```

Run the Oracle replay after the ledgers exist:

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/oracle_replay.py \
  --report-dir docs/reports/trading-strategy-eval \
  --outdir docs/reports/trading-strategy-eval
```

Collect SET intraday bars once manually:

```bash
python3 experiments/trading-strategy-eval/collect_set_intraday.py
```

The production forward-collection job is declared as `set-intraday-collect`
in `docs/ssot/infrastructure/ssot.jobs.yml` and rendered to
`systemd/generated/tony_dell/set-intraday-collect.{service,timer}`.

Outputs:

- `wave1-scorecards.json` — machine-readable unified scorecard
- `wave1-scorecards.md` — human review summary
- `ledger_<strategy>_<universe>.csv` — daily equity ledgers for basket Gods
- `ledger_mai-dual-momentum.csv` — daily MAI ledger
- `basket-position-lots.csv` — rebalance-to-rebalance allocation lots
- `basket-position-episodes.csv` — continuous economic position episodes with
  explicit entry/exit dates and `lot_ids` references
- `basket-position-paths.csv` — raw/legacy/analysis close paths for every lot
  day; larger evidence artifact, generated rather than hand-maintained
- `wave1-oracle-replay.json` / `.md` — aggregate Oracle capture/regret summary
- `wave1-oracle-episodes.csv` — per-roundtrip or per-position episode detail

## Interpretation guardrails

- Current SET stock universes suffer survivorship bias: current constituents
  only, delisted losers absent. Treat absolute basket returns as upper bounds.
- Basket entries use the existing month-end close convention: rebalance at
  month-end close, earn from the next trading day, cost as portfolio turnover.
- Basket Oracle aggregates use the primary SET100 lane for headline medians;
  SET50 sensitivity aggregates remain nested in JSON to avoid double-counting
  overlapping positions.
- `close_used` preserves the legacy scorer's fill behavior exactly, while
  `close_oracle` forward-fills explicit internal missing closes inside each
  lot for cleaner position-timing measurement. The difference is a known
  data-quality/process improvement candidate, not a silent scoring change.
- MAI dual-momentum is signal-quality evidence only because MAI index is not
  directly tradable.
- These are baseline scorecards, not promotion decisions. Forward OOS remains
  required before any pilot.
- Oracle is hindsight only: it is an upper-bound teacher/regret measure and
  must never become a live model input.
