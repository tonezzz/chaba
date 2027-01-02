# Stress-episode replay suite — runbook

Card `trading-stress-puzzle-replay-suite` (OPS-2715), program
trading-strategy-evaluation-program. Promotes the one-off
`god-survivor-stress-2026-12-18` batch into a reusable regression
suite: a **frozen episode catalog** plus a **replay harness** that any
candidate's position tape can be pushed through.

## Artifacts

| file | role |
|---|---|
| `experiments/trading-strategy-eval/stress-episodes.json` | frozen catalog (`stress-episode-catalog/v1`): 6 episodes, window bounds, expected regime labels, benchmark stats, `set_pit_stocks` panel stats for SET episodes |
| `experiments/trading-strategy-eval/stress_replay.py` | harness: `build-catalog` + `replay` + `oracle-bound`/`check-oracle-bound` subcommands; importable (`stress_sections()`) |
| `experiments/trading-strategy-eval/scorecard-schema.json` | `stress_episodes` is now a REQUIRED strategy field |
| `experiments/trading-strategy-eval/score_wave1.py` | emits `stress_episodes` per strategy on every run (`--stress-catalog`, `--stress-tape-map`) |
| `experiments/trading-strategy-eval/strategy-registry.json` | optional `stress_tape` field per strategy declares its tape path |
| `docs/reports/trading-strategy-eval/stress-replay-2026-12-24.{json,md}` | baseline replay of all 86 committed candidate tapes |

## Episodes (frozen 2026-12-24)

| id | window | primary bench | stress signature |
|---|---|---|---|
| `covid-2020-crash` | 2020-02-03→2020-04-30 | spx | SPX −33.9% maxDD, vol 62% |
| `bear-2022` | 2022-01-01→2022-12-30 | spx | SPX −25.4% maxDD grinding bear; SET ~flat (idiosyncrasy test) |
| `china-deval-2015` | 2015-08-03→2016-02-29 | spx | SSE −33.5% maxDD incl. Jan-2016 circuit-breaker |
| `set-2014-coup` | 2013-11-01→2014-07-31 | set | political crisis→coup→relief rally; panel EW −15.3% maxDD, 87% names underwater at trough |
| `set-2020-covid` | 2020-02-24→2020-06-30 | set | SET −28.8% maxDD (deeper/slower than SPX) |
| `set-2024-25-political` | 2024-08-01→2025-09-30 | set | dissolution→slide→Apr-2025 tariff leg; panel EW −35.3% maxDD, median name −18.4% |

Expected regime labels use the OPS-2712 phase-1 monthly vocabulary
(`risk-on`/`risk-off`/`chop`/`crisis`) — the catalog names expected
labels only; the classifier itself is frozen by that card.

## Tape format (liberal)

Any CSV with `date` + one equity column (`eq`/`nav`/`equity`/`wealth`,
or a `ret`/`ret_pct` return column to cumulate). Optional columns the
harness picks up:

- turnover: `turnover_bps` (÷1e4), `turnover`/`turnover_frac`, `to_long`+`to_short`
- exposure (for `exposure_flips`): `invested`, `weight`, `exposure`, `gross`, `n_hold` (>0), else `pos`/`position`/`state` (non-FLAT tokens)
- regime label (for `regime_flips` whipsaw count): `regime`, `regime_label`, `regime_state`, `regime_class`, or binary `regime_up`

All committed candidate ledgers parse as-is (`ledger_*.csv`,
`ledger_sector_basket_daily.csv`, LS-v2 monthly ledger, trendline/
mean-reversion variant ledgers).

## Metrics per (tape × episode)

- `net_ret_pct`, `maxdd_pct` — wealth relative to the last tape mark
  before `window.start`; path runs to last mark ≤ `window.end`.
- `turnover_pct` — sum of per-period turnover fractions in-window.
- `regime_flips` — count of regime-label transitions in-window
  (whipsaw count; `null` when the tape has no regime column —
  `exposure_flips` is the position-state fallback).
- `bench_corr` — Pearson corr of tape vs primary-benchmark daily (or
  monthly) returns inside the window; `null` + note on zero variance
  (flat book = correct dodge, not missing data).
- `status`: `ok` | `no-coverage` (tape doesn't span the window —
  expected for strategies born later) | `partial` coverage flag.

## Usage

```bash
# regenerate catalog stats (needs lab data dir with set_pit_stocks/)
python3 experiments/trading-strategy-eval/stress_replay.py build-catalog \
  --data <lab-data> --out experiments/trading-strategy-eval/stress-episodes.json

# replay tapes
python3 experiments/trading-strategy-eval/stress_replay.py replay \
  --data <lab-data> --catalog experiments/trading-strategy-eval/stress-episodes.json \
  --tape name=path/to/ledger.csv [--tape name2=path2 ...] \
  --out docs/reports/trading-strategy-eval/stress-replay-<date>.json --md
```

Python needs pandas+numpy only (`uv run --no-project --with pandas
--with numpy` works; no PyYAML/jsonschema).

## Scorecard wiring

`score_wave1.py` attaches `stress_episodes` to every strategy:
tape resolution = `--stress-tape-map` JSON > registry `stress_tape`
field > the `ledger_<sid>[_<univ>].csv` it wrote to `--out` this run
(primary universe preferred). Strategies with no tape get
`{"status":"no-tape","episodes":{}}` — the section is always present
because the schema requires it. New variants registered after
2026-12-24 must carry real per-episode metrics before verdict.

## Meta-policy oracle bound (OPS-2712 phase 3)

Contract (also in the catalog's `meta_policy_contract` block): the
phase-3 oracle bound MUST include the per-episode breakdown — replay
the combined sleeve NAV tape **with its regime-label column** through
`stress_replay.py`; `episodes{}` per catalog id is the breakdown
(net return, maxDD, turnover, `regime_flips` = classifier whipsaw,
`bench_corr`). The regime column is what makes whipsaw countable — a
meta-policy tape without one only gets `exposure_flips`.

The contract is executable, not just prose:

```bash
# emit the canonical artifact (meta-policy-oracle-stress/v1) —
# self-checks and exits 1 on contract violations
python3 experiments/trading-strategy-eval/stress_replay.py oracle-bound \
  --data <lab-data> --catalog experiments/trading-strategy-eval/stress-episodes.json \
  --tape oracle-bound=<path-to-combined-nav.csv> \
  --out docs/reports/trading-strategy-eval/meta-policy-oracle-stress-<date>.json --md

# validate ANY artifact's breakdown (foreign shapes accepted — the
# checker finds episode-id-keyed maps recursively)
python3 experiments/trading-strategy-eval/stress_replay.py check-oracle-bound \
  --artifact <oracle-bound-or-scorecard-or-report>.json
```

`check-oracle-bound` fails (exit 1) when: a catalog episode id is
missing from a breakdown; an `ok` episode lacks numeric
`net_ret_pct`/`maxdd_pct`; `regime_flips` is null on an `ok` episode
(tape has no regime-label column → whipsaw uncountable — the meta-policy
tape MUST carry one); or no breakdown is found at all. `no-coverage`/
`partial` episodes and honest nulls (turnover, bench_corr pearson on a
flat book) are warnings, not failures. Verified 2027-01-02 (re-verified; `strategy-registry.json` wave-3 additions do not affect replay): sector-mom12
ledger (has `regime_up`) passes all 6 episodes; the MAI ledger (no
regime column) fails with per-episode `regime_flips` violations.

## Baseline findings (2026-12-24 replay, 86 tapes)

- regime6m-gated books (sector-mom12 stock basket, LS-v2) were flat
  through covid-2020-crash AND set-2020-covid (gate down all window) —
  zero DD, zero turnover, zero flips. The gate's in-sample-selected
  value shows up exactly here.
- Always-long baskets show the failure mode the suite exists for:
  liquidity-gated-momentum corr-to-SET = 0.89–0.92 inside
  set-2020-covid (correlations → 1 in crashes), neglect-liquidity
  maxDD −33.7%/−35.7% on the same windows.
- MAI dual-momentum sat out covid entirely (FLAT, 0 flips) — the
  diversifier claim holds inside the episode, not just on average.
