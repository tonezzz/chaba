# Dispatch outcome — set-jump-hazard-model-port-gold-framewor-ee5d5e

Card: OPS-3331 — port the gold jump-hazard model to SET
(index/sector-level abs2_h5 phase 1; per-name radar/book scores phase 2).

## What changed

- **New script** `experiments/gold-thb-usd-causality/research/set_jump_hazard.py`
  — imports `research/jump_hazard.py` (gold bake-off, OPS-2302) and reuses
  its walk-forward / EVT-GPD / emp-CDF scorers / metrics verbatim
  (`JH_MIN_POS=4`, TRAIN_DAYS=1260, MIN_TRAIN_DAYS=756, up_jump 2.5%,
  abs2 = q98|ret|, h ∈ {1,5}, monthly refit). Phase 1 builds the series
  (5 index CSVs + ALL_EW + 24 EW sector baskets from set_pit_stocks ×
  set_pit_sectors.csv) and runs {A_local,B_mkt,AB}×{lr,hgb}×h{1,5} +
  UNI evt/emp per series. Phase 2 scores every classified name with the
  univariate scorers.
- **New report** `docs/reports/2026-12-25-set-jump-hazard.md` — full
  methodology, phase-1 per-series tables, phase-2 results, caveats.
- **New jobs trail** `docs/ssot/jobs/trading/2026-12-25-set-jump-hazard-port.yml`.
- **Data artifacts** (worktree `experiments/gold-thb-usd-causality/data/`,
  gitignored tier mirror): `set_jump_hazard_report.json` +
  `set_jump_hazard_scores.csv` (phase 1, 30 series), and
  `set_jump_risk_scores.csv` (1.77M rows: date,symbol,sector,ret,
  coverage,p_*/score_*/streak_*/model_* — joinable to sector radar on
  (date,symbol)) + `set_jump_risk_report.json` (phase 2, 269 names).

## Results

- **Phase 1 lifts.** abs2_h5 top-decile lift vs gold benchmark
  (4.08 LR / 4.31 EVT): SET 4.12, SET50 4.27, SET100 4.44, MAI 3.91,
  SETHD 4.57, ALL_EW 4.03. Sectors 2.13–5.87 (weak: FASHION 2.13,
  AGRI 2.47; thin-member sectors IMM/REHABCO/PROF indicative only).
  h1 lifts 2.9–7.3. UNI evt/emp win ~2/3 of h5 primaries — same
  jump-shock-detector character as gold.
- **Phase 2 ran** (gate passed): 269 names scored, per-name abs2_h5
  lift median 3.10 (max 9.20); radar/book subset (65/66 names) median
  3.18 — BTS 5.47 best, GULF 1.64 weakest. WIN unscored: no
  set_pit_stocks panel and no sector row in the tier.

## How to verify

```bash
cd experiments/gold-thb-usd-causality
/tmp/jhvenv/bin/python -c "
import json; r=json.load(open('data/set_jump_hazard_report.json'))
print(r['series']['SET']['primary_choice'])"
head -3 data/set_jump_risk_scores.csv
```

## spec_coverage

- item: "Phase 1: index/sector-level abs2_h5 jump model on SET index or sector ETFs using features already computed (sector mom12, regime6m, realized vol, drawdown)"
  status: done
  note: 30 series (5 index + ALL_EW + 24 sector baskets — no sector-ETF bars exist, EW member baskets are the substitute); features = mom252/mom126/drawdown/rv stack; report docs/reports/2026-12-25-set-jump-hazard.md
- item: "Validate with same walk-forward + top-decile lift methodology as gold-jump-bakeoff (train 1260d, min_pos 4, up_jump 2.5%)"
  status: done
  note: jump_hazard.py imported verbatim — TRAIN_DAYS=1260, MIN_POS=4, UP_JUMP=0.025, monthly walk-forward, decile_lift+Brier; lifts tabulated per series
- item: "Phase 2 (if phase1 lifts): per-name top-decile jump flags for radar/book names"
  status: done
  note: phase-1 gate passed (index h5 3.9-4.6 vs gold 4.08); 65/66 radar/book names scored (WIN has no panel/sector in tier — documented)
- item: "Output: daily jump-risk score per name joinable to sector radar"
  status: done
  note: data/set_jump_risk_scores.csv — 1.77M rows (date,symbol,sector,...,score_*,streak_*) through 2026-12-23; join key (date,symbol)

## lessons

- set_pit_stocks panel files can exist yet fail the >=60-obs / >=500-ret-day floors (GST 57 rows, GSTEEL 18, BSRC stale-ended, MRDIYT 273) — phase-2 name lists must intersect the loaded return panel, not just the sector map (fixed via `t not in R.columns` guard).
- WIN.BK appears in the radar/book union but has neither a set_pit_stocks panel nor a set_pit_sectors.csv row in the chaba-data tier — book-name coverage checks must verify both files.
- Sector baskets from set_pit_sectors.csv are current-snapshot, not PIT: delisted names drop to UNKNOWN (excluded), survivors keep today's sector — same bounded caveat as set_sector_rotation; thin sectors (<=3 mean members) produce single-name-proxy lifts.
- mn01 (4 cores) runs 4 single-threaded (OMP_NUM_THREADS=1) walk-forward shards cleanly; sklearn 1.10 emits a C-deprecation warning per fit — suppress with warnings.filterwarnings.
