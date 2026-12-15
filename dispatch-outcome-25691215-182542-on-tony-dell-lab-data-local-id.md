# Dispatch outcome — trading-cost-model-v2-pername (OPS-2585)

Card: `trading-cost-model-v2-pername` · host: tony-dell · repo: chaba
(worktree `dispatch-wt-25691215-182542-on-tony-dell-lab-data-local-id`)

## What was done

Built a per-name, per-date trading-cost model for the SET PIT universe
and re-scored every surviving strategy book against it at 1x and 2x.

**Model** (`experiments/trading-strategy-eval/cost_model_v2.py`):
`cost_bps = a + 15·z(log10 Amihud_60d) + 6·z(vol_60d)`, clipped [6,400]
bps/side, cross-sectionally z-scored per date. Intercept `a` fitted so
the liquid cohort (SET50 members / top-tercile turnover) median =
15.0 bps/side. No SET spread tape exists in the repo, so b/c are
judgement slopes — the 2x leg is the honest bound. Outputs a date×sym
panel (290 names × ~1199 days) pickled to gitignored
`data/cost-model-v2/` plus `per_name_costs.csv`.

**Distribution**: all-name median 27.1 bps/side; SET50 members 11.5;
non-member bottom cohort 37.1; per-name recent median 25.8, p90 51.0,
max 101.5 (TWZ). Floor binds only mega caps (~6 bps).

## Survivor verdicts (1x realistic / 2x stress)

| survivor | result | verdict |
|---|---|---|
| sector-mom12-pit base | +354% / +297% vs +114% bench | **survives** |
| sector-mom12-pit +overlay | +231% / +181% vs +114% bench | **survives** |
| vi-th-pit-book pit:rank | +37.3% / +34.2% total, +47.9/+44.8pp excess | **survives** |
| vi-th-pit-book pit:v1abs | ~0% total, +10.7/+8.9pp excess | **marginal** (unchanged) |
| dividend-owner | +21.7% / +21.2% CAGR, ~+16pp excess | **survives** |
| gold variants | n/a — broker book, cost already measured (YLG RT 12bps) | n/a |

Key finding: flat cost assumptions were *over*-conservative for the
survivors (they pick liquid names; vi-book median selected-name cost
18.7bps vs the 40bps flat RT assumption → rank scorer slightly
*improves* under v2). The flat-cost flaw was worst for the already-dead
illiquid-tilted families (model cost 40–100bps = 3–7x flat).

## Validation

- sector `sector-flat` leg reproduces the PIT audit's +362.7%/0.56
  bit-for-bit; `ov-sector-flat` reproduces the overlay book +236.9%.
- vi-th-pit-book flat legs reproduce `vi-th-pit-book-tr-2026-12-15.json`
  bit-for-bit (delta 0.0) before cost legs were added.
- dividend-owner v2-x1 cost/period 10.8bps ≈ flat 10.7bps (top-quintile
  names are the calibrated liquid cohort).

## Deliverables

- `docs/reports/edge-exhaust/cost-model-v2-2026-12-15.{md,json}` — report.
- `docs/reports/edge-exhaust/vi-th-pit-book-costv2-2026-12-15.{md,json}`
- `docs/reports/edge-exhaust/sector-cost-v2-2026-12-15.json` +
  `ledger_sector_costv2_*.csv` (8 legs, base+overlay books)
- `docs/reports/edge-exhaust/vi-eval-costv2-2026-12-15.json`
- Scripts: `cost_model_v2.py`, `vi_eval_cost_v2.py`,
  `set_sector_cost_v2.py` (new); `scripts/vi-th-pit-book.py` gained
  `--cost-panel/--cost-scales/--cost-fallback-bps` (committed in the
  compaction checkpoint 54fa3cc).
- Lab data staged into worktree (gitignored): `set_pit_stocks*/`,
  constituents/sectors CSVs, bench CSVs, vi caches, plus
  `bovespa/msci_em/ftse.csv` predictor series for the overlay book.

## How to verify

```bash
python3 experiments/trading-strategy-eval/cost_model_v2.py   # rebuild panel
python3 experiments/gold-thb-usd-causality/research/set_sector_cost_v2.py \
    --out docs/reports/edge-exhaust                          # sector books
python3 scripts/vi-th-pit-book.py --price-mode tr \
    --cost-panel data/cost-model-v2/cost_panel.pkl \
    --out-prefix vi-th-pit-book-costv2 \
    --baseline docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json
python3 experiments/trading-strategy-eval/vi_eval_cost_v2.py \
    --strategies skill-dividend-owner,vi-v1-no-quality,valuation-only \
    --out docs/reports/edge-exhaust
```

## Caveats

- b/c slopes judgement-set (no SET spread data); 2x is a bound, not a CI.
- Amihud on raw siamchart close×volume; TR adjustments immaterial.
- Panel covers SET PIT pool only — not MAI/US/gold instruments.
- vi-eval convention: no initial-buy cost, no weight drift (same for
  flat and v2 legs).

lessons:
- No SET bid/ask spread data exists anywhere in the repo — cost models must be calibrated by-construction (target cohort median) with an explicit sensitivity bound; don't burn time hunting for spread tapes.
- The compaction-summary auto-commit (54fa3cc) swept up in-flight edits to scripts/vi-th-pit-book.py — check `git show --stat HEAD` after a context compaction before assuming work is uncommitted.
- Flat-cost assumptions were over-conservative exactly where strategies survived (they pick liquid names); the real flat-cost damage was in the already-dead illiquid-tilted families — worth remembering when judging future screens.
- `set_timing_overlay_paper.composite_signal(data, cal, series)` needs the bovespa/msci_em/ftse CSVs in the data dir — they live only in the live checkout's gitignored data dir, not in worktrees.
- vi-th-pit-book --cost-panel flat legs reproduce the TR baseline bit-for-bit — a cheap A/B-clean assertion worth keeping for any cost-layer change.
