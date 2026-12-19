# Dispatch outcome — run-experiments-trading-strate (2026-12-19)

Card: `trading-trendline-god-family-phase1-score` (OPS-2692)
Branch: `dispatch/20261219-162151-run-experiments-trading-strate`
Commit: `a34e978aeb7` (not pushed — dispatch close-out handles merge)

## What was done

Ran `experiments/trading-strategy-eval/trendline_eval.py` over the 32
canonical cells frozen in
`docs/reports/trading-strategy-eval/trendline-god-family-phase0-2026-12-19.md`
(trend-donchian 24 + trend-regression-channel 8), against
`$DATA_DIR/gold-thb-usd-causality/data` (set_pit_stocks TR panels +
index CSVs through 2026-12-18). Window 2016-01-04→2026-12-18, split-half
2021-01-01, NW-t lag 5, per-cell-ordinal DSR vs trials.

## Results / verdicts (wave-2 seven-point contract)

- **trend-donchian (T1): INCUBATE-FORWARD (weak)** — not falsified, no
  demonstrated excess. All 18 tradeable cells NW-t<0 vs own bench;
  systematic ~40–60% maxDD reduction; best tradeable cell
  basket-ew/n120-donchian-low-20 +23.0%/Sharpe 0.31 (bench +18.65%/0.18,
  NWt −0.16, DSR 0.0119). idx-mai legs strong (+8–51%, NWt up to +2.18)
  but MAI is untradable signal-quality only.
- **trend-donchian-index (T4): INCUBATE-FORWARD**, inherits T1 (+0
  dedup — shares T1's 18 index cells).
- **trend-regression-channel (T2): REJECT** — falsified on every
  tradeable expression (net −38.7%/−29.2% set50, −34.6%/−19.4% set100,
  −31.7%/+4.3% basket-ew; whipsaw churn 69–87 RT/expression; NW-t
  −1.71…−0.49; DSR=0). Status set to `reject` in registry.
- **trend-pivot-trendline (T3): stays phase-2 gated** — no contract
  survivor; 0 cells scored.

Sensitivities (decile cohort, pre-2016 window) NOT run — no cell near a
promotion bar; would spend +32 trials for zero decision value.

## Deliverables

- `docs/reports/trading-strategy-eval/trendline-phase1/` — 32
  `ledger_*.csv` + `trendline-scorecards.{json,md}` (schema
  `trading-strategy-scorecard/v1`) + oracle replay outputs
- `docs/reports/trading-strategy-eval/trendline-god-family-phase1-2026-12-19.{md,json}`
  — family roll-up with full 32-cell table + seven-point verdicts
- `experiments/trading-strategy-eval/trendline_oracle.py` (new) —
  basket-episode Oracle replay, 289 episodes across 8 basket-ew cells
- `experiments/trading-strategy-eval/trendline_eval.py` — one-line bug
  fix: `score_expression_single` passed the OHLC frame instead of
  `df["close"]` to `run_single` (latent; `--selftest` never exercises
  the ledger path)
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `cumulative_scored_variants` 1119→1151, `pending_pre_registrations`
  reconciled, T2→reject, T1/T4 verdict notes, T3 gate note
- `experiments/trading-strategy-eval/god_wiki_pages.py` +
  `wiki-pages/` — phase-1 scorecard loading, four new per-God pages
  (Trend-Donchian, Trend-Donchian-Index, Trend-Regression-Channel,
  Trend-Pivot-Trendline); live wiki publish left to the daily
  `god-benchmark-wiki-refresh` job after merge

## How to verify

```
python3 -c "import json; d=json.load(open('experiments/trading-strategy-eval/strategy-registry.json')); print(d['multiple_testing']['trials']['cumulative_scored_variants'])"   # 1151
python3 -c "import json; s=json.load(open('docs/reports/trading-strategy-eval/trendline-phase1/trendline-scorecards.json')); print(len(s['strategies']))"                        # 32
head docs/reports/trading-strategy-eval/trendline-god-family-phase1-2026-12-19.md   # verdicts §4
```

## Notes

- No `pipeline: ci` on the card; no push performed.
- Research-only, advisory — no deploy, no live signal changes.
- The forward holdout 2026-12-19→2027-06-30 was untouched (data end =
  cap).

lessons:
- trendline_eval.py had a latent crash in score_expression_single (passed OHLC frame to run_single expecting a close series) — --selftest never exercises the ledger path; smoke-test real cells, not just selftest.
- strategy-registry.json mixes literal UTF-8 and \uXXXX escapes plus inconsistent hand-edited indentation — do NOT round-trip it through json.dumps; make surgical text edits or the diff explodes.
- god_wiki_pages.py regeneration can regress hand-committed wiki content (Pit-Liquidity-Premium reject verdict was added by hand in c02bc84) — diff generated .wiki files against HEAD before committing.
- Dispatch worktrees on con01 lack pandas — uv venv inside experiments/trading-strategy-eval/.venv works (gitignored).
