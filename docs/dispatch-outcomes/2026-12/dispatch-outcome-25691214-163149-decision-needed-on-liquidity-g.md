# Dispatch outcome — liq-momentum-demote-or-respec

## What was asked

Card `liq-momentum-demote-or-respec` (ref OPS-2419, program BEN-2373 /
`trading-strategy-evaluation-program`): decide the registry status of
`liquidity-gated-momentum` after the canonical basket-Oracle showed
-20.66% median capture over 363 SET100 episodes. Tony answered the card's
open request with **respec-then-decide**: run one re-spec pass — ungated
mom6 + alternative liquidity gates through the canonical basket-Oracle —
then bring the retire/keep decision back with numbers.

## What was done

1. Copied the gitignored SET price data (`set100_stocks/`, `set50_stocks/`,
   `set100.csv`, `set50.csv`) from the tony-dell exec checkout into this
   worktree — read-only source, nothing outside the worktree modified.
2. Wrote `experiments/trading-strategy-eval/respec_liqgate_momentum.py`,
   which reuses `score_wave1.py` engine primitives and
   `oracle_replay.basket_position_episodes`/`aggregate` unchanged — only
   the liquidity gate varies. Variants: ungated, floors 10M/20M/50M/100M/
   200M THB/day, and a relative >=25th-percentile cross-sectional gate.
   `score_wave1.py`/`oracle_replay.py` were NOT modified (a parallel
   dispatch is editing them for registry hygiene).
3. Ran the pass; `mom6-liq50m` reproduced the canonical numbers exactly
   (363 episodes, actual -2.39%, oracle +13.05%, capture -20.66%),
   verifying the pipeline.

## Result — DECISION: retire

Canonical SET100 basket-Oracle median capture by variant:

| variant | gate | episodes | actual med % | oracle med % | capture med % | capture mean % |
|---|---|---|---|---|---|---|
| mom6-ungated | none | 348 | -1.72 | +14.48 | -13.41 | -47.66 |
| mom6-liq10m | >=10M | 356 | -2.10 | +13.58 | -14.52 | -49.72 |
| mom6-liq20m | >=20M | 358 | -2.44 | +13.17 | -15.25 | -54.65 |
| mom6-liq50m | >=50M (registered) | 363 | -2.39 | +13.05 | -20.66 | -52.96 |
| mom6-liq100m | >=100M | 335 | -1.30 | +13.24 | -11.60 | -48.78 |
| mom6-liq200m | >=200M | 312 | -1.32 | +12.12 | -13.13 | -59.39 |
| mom6-liqrel-q25 | >=q25 cross-sec | 351 | -1.37 | +12.50 | -13.56 | -52.61 |

The liquidity gate was NOT the cause of the negative capture — ungated
mom6 still captures -13.41% median. The momentum factor itself
anti-predicts the hindsight-best per-position path. The registered 50M
floor is the worst variant on both capture and equity (+16.0% vs +18.3%
benchmark). Ungated mom6's equity curve (+371.6% vs +18.3%, Sharpe 0.74)
is the known survivorship-inflated momentum premium (PIT mom6 +28.9% /
Sharpe 0.22; stock-level mom6 is being marked dead by
strategy-eval-holdout-registry-hygiene) and its Oracle capture is still
negative, so it fails the program's canonical judge in every spec.

## Changes (committed on dispatch branch, not pushed)

- Merge `origin/master` into the dispatch branch resolved the anticipated
  `strategy-registry.json` conflict with the parallel
  `strategy-eval-holdout-registry-hygiene` merge: kept `status: "retire"`
  plus their `"registered": "2026-12-14"` field; dead variants and
  `sector-mom12` entries preserved. Master's regenerated wave1 scorecards
  still list the retired strategy — they are dated run artifacts and will
  refresh on the next scoring run; the registry is the source of truth.

- `experiments/trading-strategy-eval/strategy-registry.json` —
  `liquidity-gated-momentum` removed from `wave_1`, `status: "retire"`,
  `decision` block + `execution_notes` pointer added; entry kept for
  provenance. Wave 1 Gods are now `neglect-liquidity` + `mai-dual-momentum`.
- `experiments/trading-strategy-eval/respec_liqgate_momentum.py` — new
  re-spec scorer (documented in README.md).
- `docs/reports/trading-strategy-eval/respec-liqgate/` —
  `respec-scorecards.json`, `respec-oracle-replay.md`,
  `respec-oracle-episodes.csv`, `respec-position-episodes.csv`.
- `docs/ssot/jobs/experiments/2026-12-14-liq-momentum-respec-retire.yml` —
  decision trail.
- Card comms posted on `liq-momentum-demote-or-respec` (decision +
  numbers) and `trading-strategy-evaluation-program` (BEN-2373 note).

## How to verify

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/respec_liqgate_momentum.py \
  --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval/respec-liqgate
python3 -c "import json; r=json.load(open('experiments/trading-strategy-eval/strategy-registry.json')); print(r['wave_1']); print([s['status'] for s in r['strategies']])"
```

Note: re-running the scorer needs the gitignored SET CSVs (not in fresh
worktrees); copy `set100_stocks/`, `set50_stocks/`, `set100.csv`,
`set50.csv` from the exec checkout's
`experiments/gold-thb-usd-causality/data/` or re-fetch via
`live/fetch_set100_stocks.py` / `fetch_set50_stocks.py`.

## Caveats / follow-ups

- Universe is current constituents only (survivorship bias); capture
  ratios are internally valid for gate comparison, absolute returns are
  not.
- `oracle_replay.py` still names the two basket sids; future runs will
  report `episodes: 0` for the retired strategy — harmless, artifacts
  remain for provenance.
- Parallel dispatch `strategy-eval-holdout-registry-hygiene` edits the
  same registry/scorer files; merge order may need a trivial JSON
  conflict resolution (edits are in disjoint regions).

lessons:
- Dispatch worktrees lack the gitignored gold-lab data; copying
  `set*_stocks/` + benchmark CSVs from the exec checkout is much faster
  than re-fetching the ~100MB siamchart zips.
- `score_wave1.evaluate_basket` hardcodes score-by-strategy-id; a variant
  matrix is cleaner as a separate script importing its primitives than as
  a scorer modification — also avoids colliding with parallel sessions
  editing the same files.
- pandas `df.ge(series, axis=0)` broadcasts a per-row (per-date) Series
  across columns — the correct idiom for a cross-sectional quantile gate.
