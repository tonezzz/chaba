# Dispatch outcome — set-index-reconstitution-event-study-do-eb53cc (OPS-2624)

## What was done

Ran the full event study on `experiments/gold-thb-usd-causality/data/
set_index_reviews/rosters.jsonl` (55 semi-annual periods 2005-H1→
2026-H2 × SET50/SET100) against `set_pit_stocks/` daily OHLCV +
`set.csv` benchmark. Copied the gitignored lab data from the exec
checkout (`~/CascadeProjects/chaba/.../data/`) into the worktree —
all under the `data/` gitignore rule, nothing leaked into git.

Commit `0d13e06d2f6` on `dispatch/25691216-091236-unused-data-
asset-experiments-` adds:

- `docs/reports/set-index-reconstitution-2026-12-16.md` + `.json`
  (deliverable pair per card spec)
- `experiments/gold-thb-usd-causality/research/set_recon_event.py`
  (reusable eval; writes the JSON + a detail CSV to gitignored
  `data/set_recon_events_detail.csv`)

## Result

**Weak/marginal anomaly, short-side only.** Raw announcement CARs are
the textbook pattern — adds +2.9% (t=4.2), drops −2.4% (t=−3.9),
1.6–1.8× volume — but per-event placebo (same symbol/year, random
dates) cuts the incremental effect to ~+0.8–1.0%/name (t≈1.2–1.5):
most of the raw CAR is the event names' own drift (adds already
+1.5% in the 10d *before* announcement). Tradeable variant
(day-after-announcement open entry, exit at effective close, net
0.15%/side + 3.5%/yr borrow): combined +1.65%/review (t=3.2, 71%
pos, n=48 reviews) but placebo-corrected alpha ≈ +0.6% combined —
only the short-deletion leg survives (~+0.9%/position, t=1.9;
+2.0%/review t=2.3). Regime: drop-shorts earn in both regimes,
strongest in SET mom6<0 (t=5.0); add-longs only in mom6>0. April-2025
short-eligibility tightening (KorSor.(Wor) 004/2025) modeled via PIT
spells — binds on just 13 trades. Coverage: 1,077 scheduled events,
1,017 measured (74 no price file = pre-2015 legacy tickers, 31 no
effective-window coverage); announcement stats = published era
(2015+) only since XLS-era rosters carry no publish date.

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/set_recon_event.py            # rewrites the JSON
# spot-check: docs/reports/set-index-reconstitution-2026-12-16.md
# tables vs JSON keys car.*/trade.*/placebo.*
```

Requires the gitignored `data/` price files — present on tony-dell's
exec checkout; copy `set.csv`, `set_pit_stocks/`,
`set_constituents_pit.csv`, `set_pit_sectors.csv` into a worktree's
`data/` first (they are not in git).

## Notes for the board

- Calendar-known edge confirmed (announced ~2–4 weeks pre-effective)
  but harvestable margin is thin and short-leg-concentrated; natural
  follow-up = paper the deletion-short on the next announced review
  or fold into the gated sector-LS structure
  (`set-ls-expression-feasibility-2026-12-15.md` has the borrow
  channel: TTB Wealth SBL).

lessons:
- Dispatch worktrees need the gitignored `experiments/gold-thb-usd-
  causality/data/` price CSVs copied from `~/CascadeProjects/chaba`
  on tony-dell (same-host cp works; they stay gitignored).
- `rosters.jsonl` `published` exists only for PDF-era files (2015+);
  XLS-era (2005–2014) has period bounds only — announcement-window
  stats are inherently a 2015+ subsample.
- Intra-period "revised/update" roster files are corporate-action
  events, not scheduled reviews — diff consecutive docs and gate on
  `pub >= period_start` or pre-effective revisions get mislabeled.
- Raw event-study CARs on large-cap event names are mostly drift —
  the per-event same-symbol/same-year placebo diff is what separates
  signal from beta; always run it before claiming an anomaly.
- `set_pit_stocks` lacks ~33 legacy tickers (pre-2015 delisted names
  like TUF/TOC/UCOM); only `1`→`TRUE` and `CP7-11`→`CPALL` aliases
  are safe — quantify coverage before trusting early-era stats.
