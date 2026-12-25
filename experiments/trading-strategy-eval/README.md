# Trading Strategy Evaluation Program — slices 1–2

Machine-readable registry, first unified scorecards, and first Oracle replay
postprocessor for the Wave 1 Gods approved by Tony on 2026-12-14.

Canonical review brief: `Reports:Trading-Strategy-Evaluation-Program` on the
member wiki. Implementation card: `trading-strategy-evaluation-program` /
BEN-2373.

## Files

- `strategy-registry.json` — exact Wave 1 strategy definitions, universe,
  costs, horizons, caveats, deferred Gods, retired (`status: dead`)
  stock-level variants kept for provenance, and pilot strategies that
  declare a `paper_summary` evidence source (e.g. `sector-mom12`).
  2026-12-25: added `live_surfaces` (what is actually deployed per
  strategy) and gold/execution entries — `gold-champion-ladder`
  (advisory-live), `gold-dip-conditioned-accumulate` + `set-jump-hazard`
  (candidates, OPS-3330/3331), `limit-order-execution-overlay`
  (candidate, OPS-3339/3340).
- `scorecard-schema.json` — JSON Schema for the unified scorecard artifact,
  including holdout/verification discipline.
- `score_wave1.py` — reproducible scorer using the existing SET daily-data
  conventions from `research/liquidity_premium_test.py` and
  `live/set_paper_trade.py`.
- `basket-position-schema.json` — contract for the per-position evidence
  layer: allocation lots, continuous economic episodes, and raw constituent
  path rows.
- `oracle_replay.py` — Oracle replay postprocessor over the generated ledgers.
  MAI round-trips use canonical underlying-price replay; basket strategies use
  canonical closed economic-position episodes chained across rebalances while
  the same ticker remains selected. Carried-forward marks (`is_ffilled`)
  are excluded from Oracle entry/exit candidacy (schema v3).
- `wave2_tournament.py` — wave-2 replacement-God tournament verdict
  layer (card trading-wave2-replacement-god-tournament): applies the
  seven-point common contract to the wave-2 candidate slate
  (vi-quality-value, sector-mom12, global-overnight-overlay,
  mean-reversion) over already-registered evidence — zero new scored
  variants — and emits
  `docs/reports/trading-strategy-eval/wave2-replacement-tournament.json`
  (schema `wave2-tournament/v1`) alongside the hand-written `.md`
  report. Stdlib only.
- `trendline_eval.py` — trendline God family scorer (card
  trading-trendline-god-family, phase-0 freeze 2026-12-19): reference
  implementation of the `trend-donchian` (T1), `trend-donchian-index`
  (T4), and `trend-regression-channel` (T2) registry entries plus the
  frozen PIT liquidity/trend funnel for the `basket-ew` expression.
  `trend-pivot-trendline` (T3) is phase-2 gated and intentionally not
  implemented. `--selftest` validates mechanics only (panels, funnel
  cohorts, basket index, signal state machines) with NO performance
  metrics; the scored window is hard-capped at 2026-12-18 so the
  declared 2026-12-19→2027-06-30 forward holdout stays uncontaminated.
  Canonical run scores 32 pre-registered cells → scorecards + ledgers;
  phase-1 dispatch owns the actual scoring run and the
  `cumulative_scored_variants` += 32 registry increment.
- `audit_missing_closes.py` — read-only missing-close audit: source-panel
  gap inventory, path-artifact exposure, legacy-vs-policy scorer impact,
  and stale-mark Oracle fill check. Writes a JSON summary (see
  `docs/reports/trading-strategy-eval/data-quality-execution-realism.md`).
- `respec_liqgate_momentum.py` — one-off re-spec pass for the retired
  liquidity-gated momentum God: ungated mom6 plus alternative liquidity gates
  scored through the same basket engine and canonical position-episode
  Oracle. Outputs land in `docs/reports/trading-strategy-eval/respec-liqgate/`.
- `capacity_analysis.py` — execution-capacity analysis (card
  trading-execution-realism-capacity): per-pick ADV distribution vs
  position notional at candidate book sizes, book-cap grid, and the
  opt-in ADV-participation cost model (`score_wave1.py
  --adv-cost-model --book-thb`, default off = flat 0.15% x turnover)
  re-scored per book size for the basket Gods; sector-mom12 covered
  from its committed position lots. Writes
  `docs/reports/trading-strategy-eval/capacity-analysis.{json,md}` +
  `capacity-pick-events.csv`.
- `collect_set_intraday.py` — stdlib-only Yahoo intraday collector for
  ^SET.BK/^SET50.BK/^SET100.BK/^MAI.BK/TDEX.BK plus the latest known SET100
  constituent universe from the tracked point-in-time constituent file, unioned
  with any additional stock tickers present in the local daily research panel.
  It
  append/dedupes 5m/15m/1h bars so intraday history survives after Yahoo's
  trailing window expires, and also retains quote/market metadata already
  present in the chart responses.
- `collect_tfex_options.py` — stdlib-only TFEX public-API collector for the
  SET50 options complex (card tfex-options-chain-collect, OPS-3368;
  feasibility: `docs/reports/set-options-feasibility-2026-12-25.md`).
  Extends the `experiments/chirp-market-pilot/fetch_tfex_s50.py`
  session-cookie + `x-client-uuid` pattern: daily full-chain snapshot
  (all months/strikes/C/P, vol, OI, ATM, Greeks+IV), per-series EOD
  delta for every enumerated SET50_OEC/OEP option series plus SET50_FC
  futures, and a rebuilt max-volume-roll front-month continuous. Writes
  under `experiments/gold-thb-usd-causality/data/tfex/options/` —
  see "TFEX options collector" below for layout and the retention-floor
  caveat.
- `session_intraday_baseline.py` — Session/Intraday God baseline
  (card trading-session-intraday-god-baseline): builds a per-symbol-day
  feature panel from `data/set_intraday/*_1h.csv` under the explicit
  SET session calendar (ICT 10:00–12:30 / ~14:30–16:30 + auctions) and
  tests the seven intraday hypotheses (morning→afternoon, breadth
  conditioning, jump continuation/fade, close→next-day, liquidity
  tiers, global overnight, Oracle-vs-rules) with split-half IS/OOS,
  day-level stats, and the registry 0.15%/side cost model. Outputs
  `session-intraday-baseline.{json,md}` +
  `session-intraday-day-panel.csv` in `docs/reports/trading-strategy-eval/`.
- `hurst.py` — rolling Hurst exponent (R/S + DFA) on log returns with
  0.45/0.55 regime labels (card hurst-regime-detector). DFA is the
  calibrated estimator; R/S reads ~+0.08-0.12 high at W<=252.
- `hurst_eval.py` — descriptive stats + ex-post regime-gate tests for
  sector-mom12 and MAI dual-momentum + label-persistence/latency
  metrics. Verdict and full tables:
  `docs/reports/trading-strategy-eval/hurst-regime-2026-12-15.md`.
- `determinism_screen.py` — nonlinear-dynamics feature screen
  (card signal-geom-determinism-screen): rolling permutation entropy
  (ordpy), RQA determinism/laminarity (pyunicorn RecurrencePlot), and
  visibility-graph Hurst proxy (pyunicorn VisibilityGraph degree
  exponent) on set/mai/xau_thb, tested against forward 5/20/63d returns
  and realized vol with NW-adjusted Spearman ICs, quintile spreads,
  and mtf_score regime conditioning. Verdicts and tables:
  `docs/reports/edge-exhaust/determinism-screen-2026-12-15.md`. Needs
  `ordpy` + `pyunicorn` in the lab venv.
- `shadow_alerts.py` — daily shadow/paper alert lane for the Wave 1 Gods.
  Upserts `data/set100_stocks` from the siamchart current-year EOD zip,
  recomputes the registry wave_1 signals through the `score_wave1.py`
  engines (no re-implemented rules), diffs run state, and on material
  transitions (month-end basket membership changes, MAI BUY/SELL flips)
  appends `trading-opportunity-journal/v1` records to
  `~/set-eval/shadow-alerts/journal.jsonl`, POSTs a staged alert to
  board-api `/publish` (kind=milestone → Telegram `set-stocks` topic +
  board + json ledger), and rebuilds the wiki page
  `Reports:Trading-Strategy-Evaluation-Program/Journal` via `/wiki/page`.
  First run bootstraps state + open journal entries with NO alerts.
  Advisory/paper only — no real-money execution.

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
  --out docs/reports/trading-strategy-eval \
  --paper-dir ~/set-eval/paper
```

`--paper-dir` (default `~/set-eval/paper`) supplies the paper-ledger
summary JSONs for registry strategies that declare `paper_summary`
(currently `sector-mom12`, written by `live/set_sector_paper.py` via the
`set-sector-paper` job). Strategies with `status: dead` are listed in the
registry for provenance but are never scored.

Run the intraday baseline (needs the gitignored `data/set_intraday`
archive plus `data/set100_stocks/` and the daily index/global CSVs —
copy from the tony-dell lab data dir or re-run the collectors):

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/session_intraday_baseline.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval \
  --panel-csv docs/reports/trading-strategy-eval/session-intraday-day-panel.csv
```

Omit `--panel-csv` on the first run to rebuild the day panel from the
1h bars; pass it afterwards for ~30 s reruns. Requires pandas/numpy
only — no scipy (Spearman is computed via ranks).

Mechanics-only check for the trendline family (safe any time — no
performance metrics):

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/trendline_eval.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" --selftest
```

The scored run (phase-1 dispatch only — increments
`trials.cumulative_scored_variants` by 32):

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/trendline_eval.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" \
  --out docs/reports/trading-strategy-eval/trendline-phase1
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

The default symbol set is 5 reference series plus the current/latest-known
SET100 constituents and any extra file-backed research-panel tickers (currently
106 symbols, 318 series at the default 5m/15m/1h intervals). Use `--symbols` or
`--intervals` for smaller probes.

The production forward-collection job is declared as `set-intraday-collect`
in `docs/ssot/infrastructure/ssot.jobs.yml` and rendered to
`systemd/generated/tony_dell/set-intraday-collect.{service,timer}`.

The shadow-alert lane runs daily as `trading-shadow-alerts` (07:45 ICT,
after the SET data refresh chain). Manual invocation:

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/shadow_alerts.py \
  --data experiments/gold-thb-usd-causality/data \
  --state-dir ~/set-eval/shadow-alerts
```

Useful flags: `--dry-run` (compute + print events, write nothing),
`--no-publish` (state/journal/wiki only), `--no-wiki`, `--no-refresh`
(skip the set100_stocks zip upsert).

Intraday collector outputs under `data/set_intraday/`:

- `<symbol>_<interval>.csv` — append/deduped bars, stable schema
  `ts,open,high,low,close,volume`
- `_quote_snapshots.csv` — one forward-accumulating row per symbol per run
  with names, instrument type, official previous close, day open/high/low/volume,
  52-week bounds, and regular-market metadata returned by the chart API
- `_market_summary.json` — latest breadth/gainer/loser/index snapshot
- `_market_summary.csv` — forward-accumulating one-line breadth history
- `_manifest.json` — collection diagnostics, coverage/asof, errors, per-series
  row counts

### TFEX options collector

`collect_tfex_options.py` is the daily archive for the SET50 options
complex (job `tfex-options-collect`, tony-dell, 18:40 ICT, persistent).
It needs no credentials beyond the warmed session cookies +
`x-client-uuid` header proven by `fetch_tfex_s50.py`.

**Retention floor — read before relying on history depth.** The TFEX
API serves only a ~2-year ROLLING window per series (floor ≈
2024-12-25, measured 2026-12-25): once a trading day ages past the
floor it is gone from the API forever. `series-search/series` also only
enumerates recent listings (~1y of expiries), so option history older
than the earliest still-listed expired series is unreachable without
guessed symbols or the paid SET historical backfill
(USD ~1,000 for 2021–26 — see the feasibility memo). **This collector
IS the archive**: forward accumulation is the only free way to keep
deepening the sample. Expired series are fetched once then marked
complete in `state.json`, so steady-state cost is ~166 calls/day.

Outputs under `experiments/gold-thb-usd-causality/data/tfex/options/`
(gitignored, mirrored by the shared data tier):

- `<YYYY-MM-DD>/chain.json` — raw `options-trading` chain snapshot
  (all months/strikes/C/P with vol, OI, ATM, delta/gamma/theta/vega, IV)
- `<YYYY-MM-DD>/series/{SYM}.jsonl`, `<YYYY-MM-DD>/futures/{SYM}.jsonl` —
  per-series rows appended by that run (dated audit trail)
- `<YYYY-MM-DD>/s50_front_month.csv`, `<YYYY-MM-DD>/manifest.json` —
  rebuilt front-month copy + run summary (manifest written last; a
  clean manifest makes same-day re-runs skip, a manifest with errors
  self-heals on re-run)
- `series/{SYM}.jsonl` — accumulated per-series option history
  (date-sorted, deduped; one JSON object per trading day with
  OHLC/average/settlement/change/volume/OI)
- `futures/{SYM}.jsonl` — same for SET50 futures contracts
- `s50_front_month.csv` — continuous front-month (max-volume roll,
  same rule as `fetch_tfex_s50.py`)
- `state.json` — per-series `last_date` watermark + `complete` flag

Manual run / smoke test:

```bash
python3 experiments/trading-strategy-eval/collect_tfex_options.py \
  --out experiments/gold-thb-usd-causality/data/tfex/options
# flags: --force (ignore skip-if-exists), --sleep S, --max-series N,
#        --symbols A,B, --no-futures
```

Other outputs:

- `wave1-scorecards.json` — machine-readable unified scorecard
- `wave1-scorecards.md` — human review summary
- `ledger_<strategy>_<universe>.csv` — daily equity ledgers for basket Gods
- `ledger_mai-dual-momentum.csv` — daily MAI ledger
- `basket-position-lots.csv` — rebalance-to-rebalance allocation lots
- `basket-position-episodes.csv` — continuous economic position episodes with
  explicit entry/exit dates and `lot_ids` references
- `basket-position-paths.csv` — raw/scorer/oracle close paths for every lot
  day (`close_raw` / `close_used` / `close_oracle`, `is_ffilled` marks
  carried days); larger evidence artifact, generated rather than
  hand-maintained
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
- Missing-close policy (schema v3, card trading-data-quality-execution-realism):
  `close_used` carries the last observed close forward across
  ticker-absent benchmark days for at most 60 rows
  (`MISSING_CLOSE_CARRY_LIMIT`), then goes blank for unmarkable series
  breaks (delist/relist, feed death). `close_oracle` forward-fills the
  remaining internal gaps inside each lot for endpoint/MFE/MAE
  continuity, but carried marks (`is_ffilled=1`) are never Oracle
  entry/exit candidates, and lots with no markable entry are excluded
  and counted in `position_lots_skipped_unmarkable_entry`. Audit +
  before/after impact: `docs/reports/trading-strategy-eval/
  data-quality-execution-realism.md`.
- MAI dual-momentum is signal-quality evidence only because MAI index is not
  directly tradable.
- These are baseline scorecards, not promotion decisions. Forward OOS remains
  required before any pilot.
- Oracle is hindsight only: it is an upper-bound teacher/regret measure and
  must never become a live model input.

## Holdout / verification discipline (2026-12-14)

Each scorecard strategy carries `registered` (the date its exact rules
were frozen into `strategy-registry.json`), optional `holdout_start` /
`holdout_end` (a declared frozen holdout window), and a `verification`
block. A scorecard is `verified` only when its evaluation window ends
before the registry registration date (a closed pre-registration
window) or a frozen holdout window is declared; otherwise it is
`insample-only`. `sector-mom12` is the current `insample-only` case: its
2007→data-end window was produced by an in-sample eval that selected
the variant on the same window, and its forward OOS ledger only started
2026-12-14. The stock-level `mom6`/`dualmom`/`trend` variants are
`status: dead` (`p-it-artifact`) per
`docs/reports/2026-12-13-set-momentum-pit-universe.md` and are excluded
from wave scoring.
