# Dispatch outcome — industry-cluster-lead-lag-backtest (Tony directive 2026-12-14)

**Result: complete.** Backtested the SYNTEC/CK group lead-lag theory on PIT
SET monthly group returns. Honest verdict: the core
property_dev→construction channel is **dead at group level**; the broader
"economically-linked groups sequence" claim gets only marginal support
(lag-2 p=0.038 aggregate), concentrated in a few non-core pairs, with no
cost-viable edge.

## What changed

- `experiments/gold-thb-usd-causality/research/industry_linkage.py` — new
  eval reusing `set_sector_rotation.py` loaders. Re-cuts SET sector codes
  into 24 economic clusters (splits ENERG oil&gas vs power, TRANS
  airlines/infra/shipping, ICT telecom-ops vs tech-dist). Per directed
  pair × lag 1-3: partial corr of `F_ret[t+k] ~ L_ret[t]` controlling
  outcome-window SET return + follower 3m momentum (+ follower
  contemporaneous ret in strict spec), Newey-West t, delta-R². H4
  mechanical baseline per pair, BH-FDR all-pairs screen (483 pairs),
  volatility-matched random-pair discriminating test (461-pair null,
  2000 draws), sign-rule cost check, quarterly earnings mini-test.
- `docs/reports/industry-linkage-2026-12-14.{md,json}` — full report +
  machine-readable results (DONE-WHEN deliverable).
- `docs/ssot/jobs/experiments/2026-12-14-industry-linkage-leadlag.yml` —
  job trail.

## Key findings

- **property_dev→construction (theory core):** pc +0.011 lag-1,
  −0.080/−0.108 lag-2/3, −0.056 strict. Contemporaneous corr 0.75 —
  co-movement, not sequencing. Same for property_dev→conmat.
- **Discriminating test:** theory-set mean pc lag-1 0.077 vs matched-null
  0.037 (emp p=0.071); lag-2 0.041 vs −0.012 (p=0.038). Marginal,
  ~4/12 pairs drive it.
- **Survivors (suggestive):** banks→insurers (strict pc ~0.19, n=82mo),
  oilgas→petrochem (~0.08-0.11), banks→property_dev lag-1 (0.23→0.11
  strict), transport_infra→tourism **lag-2 only** (strict 0.165).
- **Reverse arrow:** construction/conmat/media *lead* property_dev
  (pc 0.18-0.20); property_dev leads banks — opposite of the stated
  developer-first direction.
- **All-pairs FDR:** lag-1 1 hit, lag-2 6 hits; transport_infra leads
  many unrelated followers = factor artifact caveat.
- **Costs:** no cost-viable edge (best +0.4-0.6%/mo gross timing, fails
  strict/multiple-testing).
- **Earnings:** xlsx_panel ~20Q, 180 pairs n=15 — noise-level; core
  theory names (AMATA/QH/SIRI, CK/STECON/SYNTEC) have no coverage.

## Recommendation left on report

Keep verdict=watch on **stock-level** order/earnings evidence; group
price lead-lag does not support the theory. Stock-level test (CK vs
AMATA/CPN directly) is the natural next card — group aggregation may
dilute idiosyncratic linkages.

## How to verify

```
cd experiments/gold-thb-usd-causality
# data pulled from tony-dell exec checkout into gitignored data/
.venv/bin/python research/industry_linkage.py --data data --out /tmp/x
# reports: docs/reports/industry-linkage-2026-12-14.{md,json}
```

Commit: `5c588d61d4b` on `dispatch/20261214-192246-tony-directive-2026-12-14-how-`

lessons:
- Dispatch worktrees lack `experiments/gold-thb-usd-causality/data/` (gitignored) — scp `set.csv`, `set_constituents_pit.csv`, `set_pit_sectors.csv`, `set_pit_stocks/`, and `set50_factsheets/xlsx_panel.jsonl` from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`; build local `.venv` (pandas/numpy/scipy).
- A write tool path typo (`dispatch-wt-20260914` vs `-20261214`) silently created a stray directory tree outside the worktree — always echo $PWD into absolute paths before write.
- argparse namespace `a` was shadowed by `a = np.array(...)` in a later loop — cost ~1 rerun; name loop arrays differently.
- Dict-key shape mismatches bite silently: `run_pair` returns `lag1/2/3` string keys, strict-merge checked int keys → strict spec silently dropped. Verify derived keys exist in JSON before writing report tables.
- Group coverage is very uneven (packaging 30mo, auto 57mo, insurers 82mo) — require >=48 overlapping months per pair and flag small-n survivors as fragile.
