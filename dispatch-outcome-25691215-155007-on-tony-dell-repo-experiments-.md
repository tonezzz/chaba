# Dispatch outcome — edge-exhaust-vi-th-pit-book (OPS-2543)

## What changed

- `scripts/vi-th-pit-book.py` (new, ~1290 lines): book-level point-in-time
  backtest of the live `vi-paper.py` selection rule. Builds a per-date PIT
  TH universe (SET50/SET100 members via `set_constituents.members_on` ∪
  top-80 by trailing-252d median turnover computed PIT-style from
  `set_pit_stocks` raw closes), scores every (date, sym) under two
  semantics — `v1abs` (vi-score.py absolute score+IV/MOS on PIT
  fundamentals, Yahoo annual timeseries + 150d publication lag) and
  `rank` (vi-backtest.py percentile-rank semantics) — then runs the exact
  book rule quarterly 2022-06→2026-12: score>=60 AND price<=0.77*IV,
  top-quintile fallback when <5 gated, equal-weight, COST_RT=0.004 on
  max(buys,sells), delist freeze at last close. Bench = EW of each leg's
  *scored* universe per scorer (vi-paper convention), gross, same
  schedule. Also runs the {55,60,65,70}×{0.70,0.77,0.85,none} parameter
  grid on the PIT universe and emits a verdict block vs the live
  kill/promotion bars.
- `docs/reports/edge-exhaust/vi-th-pit-book-2026-12-15.{md,json}`:
  canonical sim table, per-year absolute+excess tables, survivorship
  bound, grid surfaces, kill/promo verdict.

## What was found

- Benchmarks: PIT scored-universe EW **-25.6%** total vs current80 EW
  **+7.6%** — survivorship bias inflates the benchmark itself, not just
  the book's picks.
- Canonical (gate=60, MOS=0.77) PIT results: `v1abs` book -22.2% abs,
  +3.4pp excess, Sharpe -0.21, maxDD -55.2%; `rank` book +7.2% abs,
  +32.8pp excess, Sharpe 0.18, maxDD -36.0%.
- Current80 (insample-biased) results: v1abs +27.2% abs / +19.6pp
  excess; rank +21.1% / +13.5pp.
- Survivorship bound (current80 excess − pit excess): v1abs **+16.2pp**,
  rank **-19.4pp** (PIT bench is much weaker, so rank's excess looks
  larger on PIT). Absolute-return gap (same scorer, cur−pit): v1abs
  **49.4pp**, rank 13.8pp — most of the live book's headline P&L is
  universe composition.
- Parameter audit: canonical cell is NOT an in-sample spike — rank
  ranks 3/16 of the PIT grid (+32.8% vs max +64.8%), v1abs 11/16 (+3.4%
  vs median +8.0%). Parameters were not cherry-picked on the honest
  universe; v1abs's canonical cell is actually below the PIT median.
- Kill/promo verdict: PIT legs show no trailing-bench kill signal, but
  `current80:v1abs` — the closest analog to the live book — trailed its
  bench for **3 consecutive quarters** into the 2026-12 stub (book-level
  kill criterion (a) territory if it persists at refresh granularity).
  The 2025-decay pattern differs at book level: 2025 was the PIT bench's
  worst year (-17.6%) and books beat it; the decay shows in 2026 where
  current80 books lagged the +38% bench.
- Caveats documented in report: raw siamchart prices (no dividends —
  understates levels ~TH div yield on both legs, books are
  dividend-tilted so true TR excess is likely higher); PIT pool limited
  to historical SET50/SET100 members (bound is a LOWER bound on true
  bias); fundamentals still current-state for long-delisted names;
  v1abs approximates live vi-score.py (insiders neutral, div proxy,
  margin-CV, FCF-depth proxy).

## How to verify

- `python3 scripts/vi-th-pit-book.py` — reruns everything (scored views
  cached in `data/vi-th-pit-book/`, gitignored; `--refresh` to redo).
- Report: `docs/reports/edge-exhaust/vi-th-pit-book-2026-12-15.md`.
- Card comms posted on `edge-exhaust-vi-th-pit-book` with the summary.

## Notes for next time

- Two bench bugs were caught and fixed this session: (1) bench NAV was
  reset to a stale constant each rebalance (never compounded) — all
  excess numbers were inflated; (2) bench must be seeded with initial
  NAV 1.0 or it stays 0 forever. Also switched bench roster from
  all-candidates-with-price to the scorer's scored universe to match
  vi-paper's "EW of scored names" convention.
- Raw `set_pit_stocks` closes have daily moves up to +216% (THAI) and
  +162% (BANPU) — almost certainly split/bonus issues in the raw feed,
  not real moves; they inject noise into PIT returns for those names.

lessons:
- Bench portfolios in daily-mark sims need an explicit initial-NAV seed AND must compound position values — `bnav/nb` with a stale bnav silently pins the bench at ~1.0 and inflates every excess number.
- Match the live bench convention exactly: vi-paper.py benches EW of the *scored* universe per refresh, not all candidates — build the bench roster from the same scored-filtered view rows as the selector.
- `set_pit_stocks` raw siamchart closes contain unadjusted split/bonus jumps (THAI +216%, BANPU +162% single-day) — PIT price panels from this feed need a sanity filter or documented caveat.
- Survivorship bias operates on BOTH sides: the PIT universe's EW bench (-25.6%) is far weaker than today's top-80 bench (+7.6%), so excess-vs-bench can look BETTER on the honest universe even while absolute returns are far worse — report bound on excess AND absolute-return gap.
