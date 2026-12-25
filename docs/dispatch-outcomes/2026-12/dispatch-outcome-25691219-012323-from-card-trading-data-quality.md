# Dispatch outcome — trading-execution-realism-capacity

Card: `trading-execution-realism-capacity` · branch
`dispatch/25691219-012323-from-card-trading-data-quality` · commit
`c226864bda7` (9 files, +10,549/−18). Prior two attempts failed on
tony-omen in ~5s (lab data is tony-dell-local); this run on tony-dell
completed the full deliverable.

## What changed

**`experiments/trading-strategy-eval/score_wave1.py`**
- `capacity_summary(picks, turnover)` — read-only capacity diagnostics
  merged into `metrics["capacity"]` on every basket evaluation:
  per-pick ADV percentiles (the same trailing-252d-median
  close×volume panel `L` the score uses), per-rebalance binding
  (min-ADV) pick, and a book-cap grid
  (`participation × horizon × minADV × n_picks`, percentiles across
  rebalances).
- `basket_score()` extracted (behavior-identical refactor);
  `participation_costs()` + `run_monthly_score(..., book_thb=...)` —
  opt-in per-name per-side cost `flat + IMPACT_K·σ₆₀d·√(notional/ADV)`,
  capped at `IMPACT_CAP` (5%), unpriceable participation pays the cap.
- CLI: `--adv-cost-model` (default OFF = current flat-cost behavior),
  `--book-thb` (default 10M), `--impact-k`, `--impact-cap`; data.notes
  records when the sensitivity model is on.
- `score_wave1_pit.py evaluate_pit` carries the same `capacity` block.
- `scorecard-schema.json` documents `evidence.capacity` +
  `evidence.cost_model`; README file entry added.

**`experiments/trading-strategy-eval/capacity_analysis.py`** (new) —
driver that re-scores neglect-liquidity + liquidity-gated-momentum ×
{set100,set50} at book sizes 1M/5M/10M/25M/50M/100M THB under the flag,
reconstructs per-(rebalance,ticker) traded/position participation vs
ADV, and covers sector-mom12 from its committed
`basket-position-lots.csv` (entry_weight × book vs set_pit_stocks ADV
at entry). mai-dual-momentum noted as single-index (not per-name
scoped).

## Findings (docs/reports/trading-strategy-eval/capacity-analysis.{md,json} + capacity-pick-events.csv)

- **neglect-liquidity set100**: pick ADV median 19.3M THB/day, p10
  2.5M; the *worst* pick each month binds — 20%-of-ADV single-day
  book cap ≈ 4.5M THB median, ~0.1M THB in the p10 month (5-day
  slicing lifts it ~5×). Under the cost model at 10M THB book:
  579.3% → 559.7% total return; at 100M → 523.3%. Confirms §4.1:
  headline returns are signal-quality, not deployable-capacity.
- **neglect-liquidity set50**: worse tail — p10 pick ADV 0.7M THB/day;
  book caps an order of magnitude lower.
- **liquidity-gated-momentum** (retired, picks *liquid* names):
  pick ADV median 225M/358M THB/day; participation stays <1% median
  to 25M THB, but 84% monthly turnover means impact still bites —
  set100 return 16.2% → −4.4% at 100M book.
- **sector-mom12** (the live incubate candidate): group-balanced
  ~2–4%/name weights over ~35 names → median entry participation
  0.29% at 10M THB, >20%-ADV trades only on tail names past ~50M —
  roughly an order of magnitude more capacious than the
  bottom-turnover basket.

## Verification

- Default path unchanged: pre-change (`git show HEAD:`) vs post-change
  `evaluate_basket` produce identical metrics (ret 593.01 / Sharpe
  1.07 / 868 lots @ end=2026-12-14) — refactor is behavior-preserving.
- `score_wave1.py` main() runs clean with and without
  `--adv-cost-model`; committed `wave1-scorecards.*` and
  `basket-position-*.csv` deliberately NOT regenerated (card scope:
  sensitivity evidence only).
- Cost-model sanity: book→0 converges to flat cost; book_1M mean
  rebal cost ≈ flat + small impact; monotonic degradation with size.
- Committed scorecard numbers differ slightly from this run's
  headlines (579.3% vs 586.9%) — daily source-panel refresh drift,
  verified identical engine output on identical data; noted in the
  report's reading notes.

## How to verify

```bash
python3 experiments/trading-strategy-eval/capacity_analysis.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --repo . --out /tmp/capcheck   # regenerates the three artifacts
python3 experiments/trading-strategy-eval/score_wave1.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out /tmp/sw --paper-dir ~/set-eval/paper \
  --adv-cost-model --book-thb 10000000   # flag parses; note lands in data.notes
```

Trail: `docs/ssot/jobs/experiments/2026-12-19-trading-execution-realism-capacity.yml`.

lessons:
- argparse help strings treat `%` as format spec — literal `0.15%` in help text crashes add_argument with "badly formed help string"; escape as `%%`.
- tony-omen dispatch failures on trading-eval cards are environmental: the lab CSVs only exist under tony-dell's `~/CascadeProjects/chaba` exec checkout — these cards should route target_host=tony-dell.
- Book-cap for a top-N basket must use the per-rebalance MIN pick ADV × n_picks, not pick-median ADV — the worst name each month binds, and bottom-turnover strategies have near-zero-ADV tail picks that dominate the bound.
- `score_wave1.evaluate_basket` doesn't return `picks`; drivers needing pick-level detail should orchestrate `load_stock_panel` + `basket_score` + `run_monthly_score` directly (the score selection is cost-independent, so one panel load serves all book sizes).
