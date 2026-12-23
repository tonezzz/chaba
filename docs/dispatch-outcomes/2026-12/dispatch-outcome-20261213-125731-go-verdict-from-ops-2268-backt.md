# Dispatch outcome — vi-quant-phase-3 TH-scoped paper-trade tracker

Card: `vi-quant-phase-3-th-scoped-paper-trade-t-494959`
Branch: `dispatch/20261213-125731-go-verdict-from-ops-2268-backt` — commit `6fae4a77aef` (not pushed, per dispatch rules).

## What was built

`scripts/vi-paper.py` (stdlib only) — a paper-trading tracker that
operationalizes the OPS-2268 backtest GO verdict, TH names only:

- **Universe**: the ~80 liquid SET names from `vi-score.py`'s
  siamchart-turnover list. No US names.
- **Selection** (each refresh): live `vi-score.py` scoring; Phase-0 gate
  `score>=60 AND price <= 0.77*IV`, ranked by score; if <5 pass, widen
  to top quintile of the TH score distribution. Fired rule recorded per
  refresh.
- **Portfolio**: equal-weight (chosen over score-weighting — matches
  the EW benchmark, isolates the ranking signal), paper lots
  `{date, thb}`, quarterly cadence.
- **Benchmark**: equal-weight mean of the TH *scored* universe (79
  names), gross of costs — not an index.
- **Costs**: 0.15% TH round-trip on one-side traded notional
  `max(buys, sells)`.
- **Kill criteria** in the ledger: 2 consecutive refreshes trailing the
  EW universe, or live score-vs-forward Spearman <=0 for 2+ refreshes.
- **Exclusions honored**: US names; VI+/VI-/200d-SMA/ADX Layer-2 trigger.

## First refresh (2026-12-13) — baseline established

- Rule fired: **gate** — the same 6 names as the Phase-0 scorecard:
  RCL (74), TOP (69), AEONTS (65), SIRI (62), BBL (61), SPALI (60),
  ~166.7k THB each.
- NAV 998,500 THB of 1,000,000 paper (1,500 THB = 0.15% cost);
  benchmark 1,000,000 over 79 scored names; kill=alive, streaks 0.
- THCOM.BK still returns no quoteSummary price (79/80 scored) — same
  as Phase-0.
- `vi-paper.py status` verified: mark-to-market works, no trades/writes.

## Files

- `scripts/vi-paper.py` — tracker (`refresh` default, `status`,
  `--limit/--refresh/--fund-max-age/--nav`; env overrides
  `VI_PAPER_LEDGER`, `VI_PAPER_REPORT_DIR` for testing).
- `docs/reports/vi-paper-ledger.json` — persistent state (positions as
  lots, scores snapshot per refresh, periods, kill streaks).
- `docs/reports/vi-paper-2026-12-13.{md,json}` — first refresh report
  with caveats block.
- `docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml` — trail.

## How to verify

```
python3 scripts/vi-paper.py status     # mark-to-market, no writes
python3 scripts/vi-paper.py refresh    # next quarterly refresh
```

Read `docs/reports/vi-paper-ledger.json` → `periods[-1]` for rule fired,
returns vs benchmark, streaks, kill status.

## Notable implementation findings

- Yahoo `adjclose` is retroactively re-based on new dividends — the
  tracker refetches full bar history every refresh and values lots as
  `thb * adj_now / adj_at(lot_date)` under the current basis; storing
  raw adj values would silently drop dividends.
- First smoke run double-counted NAV (positions credited without cash
  debits) — fixed; verified NAV = nav0 − cost.
- Refreshes are manual/script-invoked — no systemd timer wired (deploy
  out of scope); quarterly near quarter-ends is the intended cadence.
  Flagged on the card as a follow-up if scheduling is wanted.

lessons:
- Paper-trade ledgers must debit/credit cash on BOTH sides of every trade — position-only accounting silently doubles NAV.
- Yahoo adjclose is retroactively re-based on new dividends: never persist raw adj entry prices; store {date, thb} lots and re-look-up entry adj under the current fetch basis.
- `git check-ignore` before choosing a state path: `data/` and `reports/` are gitignored in chaba — durable generated state belongs in `docs/reports/`.
- curl to Yahoo needs a browser UA or it 429s instantly; the repo's `Mozilla/5.0 ... chaba-vi-score` UA works.
- `--limit N` smoke runs of fetch-heavy scripts must point ledger/report paths at /tmp (VI_PAPER_LEDGER env) or they poison the real state file.
