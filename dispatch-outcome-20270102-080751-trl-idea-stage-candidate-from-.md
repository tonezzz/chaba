# Dispatch outcome — set-news-sentiment-drift (OPS-3814)

## What was done

Promoted the GDELT SET news-sentiment signal to a fully-scored Trading-God
candidate under the TRL contract, end to end:

- Froze exact rules BEFORE scoring (`experiments/trading-strategy-eval/
  set_news_sentiment_eval.py`, `definition_hash e1620922a6390dcb`):
  sentiment ffill+shift(1) T+1 lookahead guard, n_headlines==0 masking,
  pre-registered SENT_FLOOR=0.10, four arms (drift/rev × lf/ls),
  close-fill exec at 0.15%/side on first-earnings-day convention matching
  `set_backtest.simulate`, window 2021-01-05→2026-12-17.
- Scored **21 variants**: 12 index cells (4 arms × set/set50/set100),
  2 basket cells (drift-lf/rev-lf × SET50-PIT-EW with PIT membership +
  50M THB/day liquidity gate on tr_close), 7 sensitivities (next-open ×4,
  floor {0.05,0.20} ×2, cost×2 ×1). `cumulative_scored_variants += 21`
  declared for the registry-sync path.
- Oracle timing bounds per cell, IS/OOS split at 2025-01-01, per-year
  folds, gross-vs-net decomposition, signal diagnostics (IC, fwd1/fwd5
  event study, effective-n).
- Stress-catalog replay via `stress_replay.stress_sections` on position
  tapes (bear-2022 + set-2024-25-political covered; 2014/15/2020 episodes
  no-coverage — tape starts 2021).

## Result — verdict: REJECT

All 14 canonical cells negative net of costs. Canonical `rev-ls@set`:
−3.53% total / CAGR −0.60% / Sharpe −0.098 / maxDD −16.0% vs SET
buy-hold −4.44%. The interesting finding: **the contrarian signal is
real but uninvestable** — rev-ls@set gross +29.2%/6y is fully consumed by
29.3% cost drag (~195 turnover units); drift direction is gross-negative
(−18.6%) i.e. anti-predictive. Consistent with OPS-2290/OPS-2456 NULLs and
the earlier `H_sent_solo` score (Sharpe −1.2..−1.6). Sole positive cell
(rev-ls floor=0.20 sensitivity, +2.4%/Sharpe 0.22) fails multiple-testing
with IS→OOS decay.

## Deliverables (all committed on the dispatch branch)

- `docs/reports/trading-strategy-eval/set-news-sentiment-drift-2027-01-02/`
  — `scorecard.json` (trading-strategy-scorecard/v1, validates clean via
  `score_wave1.validate_scorecard()`), `results.json`, `ledgers/` (14
  daily CSVs), `tapes/` + `stress-replay.json`, `registry-entry.json`
  (proposed registry block, status=reject — `strategy-registry.json`
  NOT edited per card constraint).
- `docs/reports/trading-strategy-eval/set-news-sentiment-drift-2027-01-02.md`
  — full report.
- `experiments/trading-strategy-eval/set_news_sentiment_eval.py` —
  reproducible eval (`--data` tier path documented in docstring).
- `docs/reports/trading-lifecycle/set-news-sentiment-drift/stage-0.json`
  (pass — graveyard gate, not-a-rerun justification) and `stage-1.json`
  (dead — screen kill).

## How to verify

```
python3 experiments/trading-strategy-eval/set_news_sentiment_eval.py \
  --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval/set-news-sentiment-drift-2027-01-02
# then re-validate: score_wave1.validate_scorecard(scorecard.json) -> []
```

Requires pandas (used `~/CascadeProjects/trading-research/.venv/bin/python`;
the lab `.venv-bench` has no pandas on this host).

spec_coverage:
  - item: "Data: news_sentiment_set_hist.csv + news_sentiment_set_lexicon.csv (GDELT daily)"
    status: done
    note: "hist CSV scored (2151 covered rows); lexicon/live series ~20d coverage — construct seam documented, live retest = forward accumulation per OPS-2456"
  - item: "Existing machinery sentiment_eval.py + score_window.py variants as prior art"
    status: done
    note: "conventions reused (ffill+shift(1), SENT_FLOOR=0.10, held=target.shift(1), cost-on-first-earnings-day); prior NULLs cited in graveyard search"
  - item: "Frozen rules before scoring"
    status: done
    note: "EXACT_RULES dict -> definition_hash e1620922a6390dcb frozen before the scored run; grid fixed at 21 variants"
  - item: "Cost model 0.15%/side"
    status: done
    note: "flat-15bps-side on |delta held|; LS flip = 0.30%; cost-x2 sensitivity cell included"
  - item: "Walk-forward/PIT"
    status: done
    note: "parameter-free rules (nothing to fit); T+1 sentiment guard + PIT index membership; IS/OOS 2025-01-01 split + per-year folds reported"
  - item: "Oracle replay where basket-based"
    status: done
    note: "per-cell perfect-foresight timing bounds on same underlying+costs (astronomical upper bounds, reported as bounds not candidates)"
  - item: "Multiple-testing registration (cumulative_scored_variants += N)"
    status: done
    note: "21 declared in results.json meta + registry-entry.json multiple_testing block for registry-sync path"
  - item: "Done-when: scorecard JSON + ledger + registry entry status per evidence"
    status: done
    note: "scorecard.json validates clean (status=reject); 14 ledgers; registry-entry.json proposed block — strategy-registry.json untouched per 'do NOT edit directly'"
  - item: "Report in docs/reports/trading-strategy-eval/"
    status: done
    note: "set-news-sentiment-drift-2027-01-02.md + artifact dir"

lessons:
  - "Gross-vs-net decomposition is the money table for cost-bound signals: rev-ls sentiment had +29%/6y gross fully eaten by 29% cost drag — always report prod(1+gross_ret) alongside net."
  - "set_backtest.simulate charges cost on the first EARNINGS day of a position change (trans of held, not target) — match that convention or cost timing drifts one day."
  - "trading-research/.venv has pandas; chaba/.venv-bench does NOT — use it for lab eval scripts on idc02."
  - "stress_replay.load_tape wants columns named eq/turnover/exposure — ledger 'exposed'/'held_pos' names don't match; write tapes with an explicit 'exposure' column."
  - "Basket liquidity gates reindexed to the eval calendar lose pre-window history — expect ~min_periods warmup of thin eligibility at window start (conservative, hits benchmark too)."
