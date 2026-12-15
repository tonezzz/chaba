# Dispatch outcome — edge-exhaust-vi-us-universe-bound (OPS-2544)

## What was done

Built tiered US universes and re-ran both VI-US selection instruments
per tier to bound the survivorship bias of the ~89-name incumbent
list:

- **Tiers** (`scripts/vi-us-universe-tiers.py`, new): t1 = incumbent
  `US_TICKERS` (89, verbatim); t2 = +S&P500/Nasdaq-100 remainder (521);
  t3 = +S&P400 (920); t4 = +S&P600 (1,276 after the same $25M median
  daily-$vol screen as `vi-us-universe.py`, applied to added names
  only). Constituents from Wikipedia lists fetched 2026-12-15,
  cached with `fetched_at` in `data/vi-us/constituents-tiers.json`;
  committed symbol lists under
  `docs/reports/edge-exhaust/vi-us-universe-bound-2026-12-15/tier-t*.json`.
- **Rank instrument**: `vi-backtest.py --no-th --us-file` per tier
  (new flags `--us-file/--us-tier/--no-th/--reports-dir`), 18
  quarter-end PIT obs each, publication-lag fundamentals.
- **Book-rule analog**: `vi-paper-replay.py --region US --cost-rt`
  per tier at 0.10% and 0.15% RT (new `--cost-rt` flag; default 0.4%
  unchanged for TH).
- **Current snapshot**: `vi-us-score.py --symbols-file` on t4
  (1,276 names, 6+2 parallel chunks merged; new `--symbols-file/--tier`
  flags), sliced per tier — absolute scores are per-name so slicing
  the widest run is exact.
- **Audit + assembly**: `scripts/vi-us-universe-bound.py` (new)
  computes per-tier stats, bias bound, and the absolute-gate vs
  rank-top-quintile selection audit.

## Findings (full writeup: docs/reports/edge-exhaust/vi-us-universe-bound-2026-12-15.md)

- Rank Q5−Q1 12m: t1 **+5.0%** → t2 **−39.8%** → t3 −28.5% → t4
  **−26.0%**; per-date ρ ≈ −0.035 (t≈−2.2), negative in 9 of last 10
  scored dates. The incumbent edge was a small-universe artifact —
  no US rank edge exists at breadth.
- Book excess vs EW tier bench @0.15% RT: t1 +27.0pp, t2 +4.7pp,
  t3 +39.6pp, t4 +27.2pp — width-invariant (bias bound −0.2pp) but
  non-monotone and driven by cyclicals/value selections; in-sample
  factor timing, not validated edge.
- Gate pass rates (current): 1.2% → 2.9% → 4.0% → 4.2% by tier;
  score means 60.3 → 57.5; degenerate ≈13% everywhere.
- Selection-semantics audit: absolute gate vs rank-top-quintile
  selected **identical books on 0/18 dates** in every tier (mean
  Jaccard 0.13–0.23); rank-quintile underperforms its bench
  (−0.5~−0.8%/qtr) while the gate book beats it (+0.3~+1.4%/qtr) —
  the MOS/value leg does the work; the two semantics are not
  interchangeable.
- Recommendation posted on card: **keep US mark-only**; US
  rank-selection falsified at breadth; only the gate+MOS book is a
  forward-test candidate via the existing shadow book.
- AUD-2539 (`vi-score-pit-audit-2026-12-15.md`) landed concurrently —
  referenced: obs path uses the 150d publication-lag convention
  (safe per its annual-filing analysis); EDGAR `--asof` mode was not
  used (contaminated per that audit).

## Verification

- t1 backtest reproduces published US leg (ρ≈+0.04, hit 47.4% vs
  47–48%); t1 replay at 0.4% convention ≈ published +23.4pp excess.
- vi-us-score chunk merge cross-checked vs `vi-us-scores-2026-12-14`
  on the 85-name overlap: mean |Δscore| 0.11, gate flags identical.
- 185 transient Yahoo "no daily bars" errors from parallel scoring
  were re-run and resolved; 2 permanent EDGAR errors remain (unmapped
  tickers).

## Files

- Commit `dce424ade06` on `dispatch/20261215-145218-repo-chaba-scripts-vi-us-py-co`
- Report + JSON: `docs/reports/edge-exhaust/vi-us-universe-bound-2026-12-15.{md,json}`
- Evidence dir: `docs/reports/edge-exhaust/vi-us-universe-bound-2026-12-15/` (~73MB: 4 backtest JSONs, 8 replay JSONs, t4 scores JSON, tier lists)
- Card comment posted with outcome.

lessons:
- vi-backtest cross-sectional ranks are per-(date×region)-within-universe — tier supersets must each get their own run; you cannot slice a wide-universe run into tiers.
- vi-us-score absolute scores ARE per-name — scoring only the widest tier and slicing by membership gives exact per-tier distributions at ~1/N the fetch cost.
- Parallel vi-us-score chunks (6-8 procs) trigger Yahoo "no daily bars" throttling on ~15% of names — budget a serial re-run pass for error symbols; facts/CIK caches make it cheap.
- `vi-paper-replay.py`'s owner snapshot is TH-only; US obs have no owner fields so `--neutral-owner` is a no-op for region=US — don't bother passing it.
- candle-backtest.fetch_bars and vi-backtest.fetch_bars are different fetchers/caches (data/vi-us/bars vs data/vi-backtest/bars) — a symbol can have bars in one and fail in the other under load.
