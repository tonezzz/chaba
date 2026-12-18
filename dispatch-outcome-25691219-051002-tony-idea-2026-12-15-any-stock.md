# Dispatch outcome — ops-election-window-study (OPS-2565)

## What was done

Tony's idea: "any stock politicians use to pump the money? how can we
test this and prove it with numbers?" Built and ran the full loop:

1. **Catalog** — `experiments/election-window-study/catalog/elections.yml`:
   25 dated Thai political events with confidence flags — 3 general
   elections (2019-03-24, 2023-05-14, 2026-02-08 snap+referendum),
   5 local elections (PAO/municipal/TAO/BMA/PAO-by-elections),
   11 political-crisis dates (PM changes, dissolutions, no-confidence
   votes through the scheduled 2026-12-11 vote), 4 policy
   announcements (EV3.5, digital wallet x2, debt relief).
2. **Political-exposure registry** —
   `docs/ssot/trading/political-exposure.yaml` (schema
   `chaba.political-exposure/v1`): 14 names extending the OPS-2525
   filing-verified group registry with politician/donor links,
   confidence-flagged (state SOEs + reported party-donor ties).
3. **Event study** — `experiments/election-window-study/event_study.py`:
   EW sector/size/political baskets vs cap-weighted SET index,
   windows [-60,+30]td in phases, placebo bootstrap (12,562 non-event
   starts) + per-event percentiles + era-adjusted robustness.
   Data: SET index 1975→2026-12-17 + 292 stock panels scp'd from
   tony-dell's gitignored lab cache.

## Result

**No pump signature — all four pre-registered hypotheses NOT
SUPPORTED.** Index flat around elections; no pre-runup/post-reversal;
patronage sectors nothing robust (CONS worst); political basket flat
vs peers. Secondary anomaly: EW small-cap basket underperforms around
political-crisis windows (pctile ~0.00) but crisis dates cluster in
the 2024–26 era of structural EW-vs-cap-weight derating — flagged as
confounded, hypothesis-generating only. Full write-up:
`docs/reports/election-window-study-2026-12-19.md`; trail:
`docs/ssot/jobs/trading/2026-12-19-election-window-study.yml`.

## Verify

```
cd experiments/election-window-study
python3 event_study.py        # needs data/ (gitignored; scp from tony-dell)
```

Committed on `dispatch/25691219-051002-tony-idea-2026-12-15-any-stock`
(5 files, +685). Card comms posted (progress + final).

lessons:
- Dispatch worktrees again lack gitignored SET panels — scp
  `set.csv` + `set_pit_stocks/` + `set_pit_sectors.csv` +
  `set_constituents_pit.csv` from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`; ~57M, fast on tailscale.
- pandas here is old: `DataFrame.mean`/`Series.sum` reject `min_count` — use `notna().sum()` masking instead.
- Index-alignment bug class: basket Series are date-indexed but a
  RangeIndex benchmark silently yields all-NaN excess — always build
  `r_set` with `index=cal` before subtracting.
- `set_constituents_pit.csv` has no open-ended rows — current members
  carry `valid_to` = period end (e.g. 2026-12-31); filter by
  `valid_from <= today <= valid_to`, don't look for NaN.
- Event studies on clustered political dates need era-matched
  placebos: EW-vs-cap-weighted drift in 2024–26 (-0.071/91td) is large
  enough to fake "crisis underperformance" signal vs all-history pools.
