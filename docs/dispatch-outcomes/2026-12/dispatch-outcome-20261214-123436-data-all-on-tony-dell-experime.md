# Dispatch outcome — gold-flow-backtest (OPS-2391)

**Result: complete.** All three backtest asks delivered on clean post-OPS-2298 prices; honest verdict is that flows don't lead gold — with one suggestive exception (spec de-grossing).

## What changed

- `experiments/gold-thb-usd-causality/score_window.py` — added `load_gld_flow()` / `load_cot_mmnet()` / `build_flow_frame()` / `flow_at()` and three variants: **flowgate** (≡ existing cotgate rule, named for the card), **flowz** (keep threshold signal only when it agrees with Δtonnes-5d z-score direction or mm_net 4-report direction), **flowfade** (contrarian flip when extreme ETF creations/redemptions coincide with crowded spec positioning). GLD features availability-lagged +1d, COT +4d — no lookahead.
- `experiments/gold-thb-usd-causality/flow_eval.py` — new standalone eval: quintile tables of next-5-session gold returns vs `tonnes_dt5`, `tonnes_z5`, `mm_pctile`, `mm_dir` (writes `data/flow_eval.json`, gitignored/regenerable).
- `data/predictions.csv`, `data/scored_window.json` — regenerated artifacts now carrying all 9 variants.
- `docs/reports/2026-12-14-gold-flow-backtest.md` — full variant table, verdicts, data-quality notes, honest priors.
- `docs/reports/2026-12-14-gold-flow-vs-narrative.md` — Tony's verification ask: method + 6 real Dec-2026 claims checked against GLD tonnes (all accurate to the decimal) + scope limits (China/CB not in GLD).

## Key findings

- **Variant table (last-30 OOS window to 2026-12-11):** threshold 11/30 (0.367); flowgate/cotgate 11/30 on 30% fewer signals (OOS acc 0.528 vs 0.521 — weak positive, suppressed days were the model's worse calls); flowz 12/30 but OOS acc 0.510 — **reject** (it filtered out the *better* calls, 53.8% suppressed vs 51.0% kept); flowfade 11/30, only **16 triggers in 11.5y**, 6/16 on flips — underpowered, no evidence.
- **Standalone:** no unconditional prediction from ETF flows (all Spearman |ρ|<0.02, p>0.25; both flow extremes show positive drift — creations chase price). **mm_dir is the one real signal:** specs cutting mm_net → +0.167%/wk fwd vs +0.038% when adding (p=0.020) — contrarian de-grossing precedes better gold weeks. Suggestive; worth a dedicated multiple-testing card.
- **Verification angle:** GLD tonnes is exact ground truth for SPDR claims — recent headlines citing it verified to ±0.01t. It cannot verify "China/central-bank/institutional" claims (SGE/PBoC/WGC lags) — documented in the narrative note.

## Data notes

- gld_flows.csv: ~206 NaN holiday rows/yr-pattern handled (drop before diff); ~44% zero-delta days are real no-flow days; one 5d gap (2012-10-31, Hurricane Sandy); archive lags prices ~1–3d.
- Live data lives only on tony-dell exec checkout (gitignored); pulled via `ssh tony-dell` + ran in a local `.venv` (pandas/scipy/statsmodels). Price CSVs restored to HEAD post-run to keep the merge surface small — the daily job refreshes them anyway.

## How to verify

```
cd experiments/gold-thb-usd-causality
.venv/bin/python score_window.py   # needs live data CSVs from tony-dell
.venv/bin/python flow_eval.py
# tables: docs/reports/2026-12-14-gold-flow-backtest.md, data/scored_window.json → flow_variants
```

lessons:
- Dispatch worktrees lack the live `experiments/gold-thb-usd-causality/data/` CSVs (gitignored `data/` rule) — scp the needed files from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` (ssh alias is `tony-dell`, not `tony-dell-m2m`), build a local `.venv` (also gitignored) rather than running on the exec checkout.
- `returns.csv` is regenerable without full `analyze.py`: inner-join xau/usd_thb/usd_eur closes → log → diff (usd_eur starts 2014-11, which caps the OOS universe there).
- Restoring refreshed tracked price CSVs to HEAD before commit keeps dispatch merges clean — the daily job re-refreshes them; commit only code + the JSON/predictions artifacts that carry results.
- Joint-extreme gates (|z|>2 AND pctile tail) can be too rare to evaluate — flowfade fired 16× in 11.5y; check trigger counts before trusting a variant's accuracy.
