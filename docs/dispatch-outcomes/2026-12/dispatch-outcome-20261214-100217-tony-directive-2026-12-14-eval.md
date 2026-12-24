# Dispatch outcome — set-sector-rotation-eval (2026-12-14)

Card: `set-sector-rotation-eval-does-sector-mom-de7df9` — Tony directive:
evaluate SET sector rotation seriously as a pilot before the idea is
forgotten.

## What was done

Built the full eval pipeline on tony-dell's exec checkout (stock data
only exists there — known pitfall), then committed code + reports to
this worktree (branch `dispatch/20261214-100217-...`, commit
`d2a2f4791c7`; not pushed, per dispatch rules).

New files:

- `experiments/gold-thb-usd-causality/live/fetch_set_sectors.py` —
  harvested SET sector/industry codes for all 323 PIT symbols via the
  set.or.th `stock/{t}/overview` API (Incapsula-warmed playwright
  session, resumable). Result: `data/set_pit_sectors.csv` on tony-dell,
  280/323 classified (43 UNKNOWNs are mostly delisted names the API no
  longer serves). **Classification is a current snapshot, not PIT —
  disclosed in the report.**
- `experiments/gold-thb-usd-causality/research/set_sector_rotation.py` —
  the eval: monthly EW group return indices from PIT members (union of
  SET50+SET100 intervals, 288 priced symbols), last-trading-day month
  ends (avoids the resample("ME") calendar-label pitfall), 45-day
  live-gate for delistings, tercile momentum sorts at 1/3/6/12m on two
  granularity levels, market-regime conditioning, cross-group lead-lag,
  0.15% cost, walk-forward only.
- `experiments/gold-thb-usd-causality/live/set_sector_paper.py` —
  mark-only monthly paper ledger (set_factor_paper.py style) for the
  surviving variant.
- `docs/reports/set-sector-rotation-2026-12-14.{md,json}` — full report
  + machine artifact; `docs/reports/set-sector-paper-...-2026-12-14.json`
  — ledger summary snapshot; `docs/ssot/jobs/experiments/
  2026-12-14-set-sector-rotation-eval.yml` — decision trail.

## Results (239 months, 2007-01 → 2026-12)

- **H1 sector momentum: weak-positive.** Fine-level (~15 groups) spreads
  positive at all lookbacks; best gross t≈2.2 (mom1), net-of-cost
  ~2.9–6.5%/yr; 13–15/20 positive years. Marginal under multiple-testing
  — the pattern, not any single cell, is the evidence.
- **H2 global vs sector: regime matters a lot.** With SET trailing-6m >
  0, fine mom12 spread = +17.4%/yr (t=3.84, hit 66%); with ≤ 0,
  −5.3%/yr. Sector momentum is a bull-market phenomenon — "maybe it
  match global" confirmed. Cross-sectionally demeaned momentum
  unchanged → genuine sector rotation, not disguised market beta.
- **H3 granularity: fine wins** at every lookback (e.g. mom1 t 2.23 vs
  1.46 coarse).
- **H4 linkage/cluster: not supported.** Lead-lag corr 0.0995 vs
  mechanical expectation 0.073 (own-momentum × co-movement) — mostly
  arithmetic. Within-industry corr 0.550 vs between 0.522 — no real
  cluster structure. SYNTEC-style leader→follower thesis rejected.

## Ledger (pilot, wired)

`live/set_sector_paper.py --tag sector-mom12 --regime6m` — fine-sector
mom12 top-tercile EW, flat when SET trailing-6m ≤ 0. In-sample
2007→2026-12: +358% total, CAGR 7.97%, Sharpe 0.55, maxDD −44%,
invested 137/239 months — vs SET buy-hold +112% and EW-all-PIT +49%.
Ledger lives at `~/set-eval/paper/ledger_sector_sector-mom12_mom12_
regime6m.csv` on tony-dell; **the regime gate was selected on this same
window, so treat all gated numbers as hypothesis-generating — the
ledger exists to accumulate forward OOS.** Rerun monthly.

## How to verify

```
# on tony-dell exec checkout:
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
.venv/bin/python research/set_sector_rotation.py --from 2007-01-01 \
    --out /tmp/set-sector-rotation   # ~3-4 min, needs data/set_pit_sectors.csv
.venv/bin/python live/set_sector_paper.py --from 2007-01-01 \
    --tag sector-mom12 --regime6m    # writes ~/set-eval/paper/*
```

Report: `docs/reports/set-sector-rotation-2026-12-14.md`.

lessons:
- set.or.th `/api/set/stock/{t}/overview` returns sector/industry codes for any ticker but is Incapsula-gated — reuse fetch_set_bulk's warmed-page `api_fetch`; delisted tickers 404 -> UNKNOWN (that's ~13% of PIT symbols, mostly pre-2015 names).
- `stock_overview.json` field semantics are swapped vs `stock_info.json`: overview `sector`/`industry` hold CODES, `sectorName`/`industryName` hold Thai names; info endpoint has them reversed.
- Sector classification snapshot ≠ PIT: 43/323 PIT symbols unclassifiable (delisted) — acceptable for a pilot, disclose and move on rather than blocking.
- Playwright sector harvest of 323 tickers ≈ 25 min sequential — resumable by design; don't restart it.
- The resample("ME").last() month-end pitfall is real and bit-free here only because month_ends() uses last trading day per month explicitly.
