# Dispatch outcome — vi-assess.py (card vi-assess-automated-5-block-assessment-d-105d45)

## What changed

- **New script** `scripts/vi-assess.py` (~640 lines): emits the VI 5-block
  human-assessment template for any ticker. Blocks 1–4 machine-filled,
  block 5 (verdict) left blank with a buy/watch/reject prompt.
- **New outputs** `docs/reports/assessments/`: 24 draft `.md` files +
  `index-2026-12-13.md` (all gate-passers + all 6 vi-paper holdings).
- **Job trail** `docs/ssot/jobs/trading/2026-12-13-vi-assess-drafter.yml`.

## Data sources used (all read-only)

- `docs/reports/2026-12-12-vi-score-phase0-run2.json` — primary scorecard
  (score, gate, subscores, sector, industry; TH+US universe).
- `docs/reports/2026-12-12-vi-score-phase0.json` — run-1 supplement for
  metrics run-2 lacks (earnings_yield, P/B, market_cap); its gate is
  computed as score>=60 & mos_flag since rows carry no gate field.
- `docs/reports/vi-flags-2026-12-13.json` — forensic flags + ledger
  price overlay; `vi-flags-backtest-*.json` supplies the
  "interrogate-not-avoid" context line per severity bucket.
- `docs/reports/vi-sector-decay-2026-12-13.json` — inverted sectors =
  spearman<0 (Consumer Cyclical, Utilities, Real Estate + Healthcare,
  Comm Services). Restricted to `.BK` names — the study is TH-universe.
- `docs/reports/vi-paper-ledger.json` — `--holdings` positions.
- `docs/reports/vi-backtest*.json` — latest PIT obs per sym as metric
  fallback (pb/pe/ey/mktcap/div_yield_ttm).
- `data/vi-backtest/bars/<sym>.json` — daily bars cache-first via
  vi-backtest.fetch_bars (same fetch-on-miss pattern as vi-flags.py);
  yields 52w-range position, 6m/1y adj momentum, sma200.
- Fundamentals meta: `data/vi-score/fundamentals/<sym>.json` quoteSummary
  scan for longBusinessSummary; on miss a live
  quoteSummary(assetProfile,quoteType,defaultKeyStatistics,price) fetch —
  results kept in memory only, never written back to caches.
  `--no-network` disables all live fetches.

## Result

- `vi-assess.py BBL.BK` → complete draft (all 5 blocks populated).
- `vi-assess.py --holdings` → 6 drafts + index.
- `vi-assess.py --gate --holdings` → 24 drafts + index (22 gate-passers
  incl. 2 run-1-only TH names + RCL/SPALI non-gated holdings).
- Index annotates sector + inverted-sector status; 9 gated TH names in
  inverted sectors carry the "extra skepticism" note (SIRI.BK holding
  included). US names correctly NOT inverted-marked.
- Each draft carries YAML front-matter `sym/date/verdict` for the later
  verdict-vs-returns calibration aggregator.

## Constraints honored

Advisory only — vi-score.py, vi-paper.py, and all live rules untouched;
no scoring/selection code paths modified. Read-only over caches (live
meta results are not persisted).

## How to verify

```
python3 scripts/vi-assess.py BBL.BK --outdir /tmp/x   # single symbol
python3 scripts/vi-assess.py --gate --holdings       # full batch
ls docs/reports/assessments/
```

## lessons:

- Yahoo `defaultKeyStatistics` does NOT carry marketCap — it's in the
  `price` module (summaryDetail); quoteSummary module lists must include
  `price` for mktcap.
- vi-backtest bar records are `[t,o,h,l,c,v,adj]` — close is index 4,
  adjclose index 6; using b[5] silently yields volume.
- run-1 scorecard `components` are 0-1 fractions, run-2 `subscores` are
  0-100 — normalize before display or the table lies.
- sentence-splitting longBusinessSummary breaks on "Inc./Corp." names —
  hard-truncate at a char cap instead.
