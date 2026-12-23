# Dispatch outcome — edge-exhaust-pit-universe-delisted (OPS-2568)

## What was done

Follow-on to `edge-exhaust-vi-th-pit-book`. Task branches resolved as:

1. **Source audit (done).** Delisted *prices* are already fully covered by
   `set_pit_stocks` (siamchart EOD archive). Delisted *fundamentals* are NOT
   obtainable today: Yahoo returns zero datapoints for all 12 dark candidate
   names (verified live 2026-12-15); SET website API + weblink.set.or.th are
   Incapsula-403 even via the repo's headed-Chrome/xvfb technique that worked
   2026-12-13; local `xlsx_panel` covers only 52 current tickers; data.go.th
   has only SEC aggregate market stats; settrade is Incapsula-walled; stooq
   has no SET; Wayback has no delisted company profiles.
2. **Extension branch: not taken** (fundamentals unobtainable).
3. **Analytical bound (done).** New script
   `scripts/vi-th-pit-universe-delisted.py` re-uses the PIT panel +
   candidates + the prior report JSON to compute, per quarter: EW bench over
   ALL priced candidates (incl. unscorable) vs scored-only, and book-return
   scenarios at expected/stress/worst unscorable pick-share.
4. **MAI: not feasible** — no PIT constituents roster or price files exist
   (`set_constituents_pit.csv` = SET50+SET100 only).

## Key numbers

- Dark cohort: 12 names, 67/1872 candidate-quarters (3.6%).
- True PIT bench −27.6% vs reported −25.6% → bench bias −2.0pp (proxy
  validated: excl-cohort compounds to −25.70% vs reported −25.59%).
- Book totals: v1abs −22.2%→−23.4% expected (worst −31.8%); rank +7.2%→+4.2%
  expected (worst −42.2%).
- Updated survivorship bound (cur80 excess − PIT excess): v1abs reported
  +16.2pp → range +15.4 to +23.8pp; rank reported −19.4pp → range −18.3 to
  +28.0pp. Plausible residual bias only ~1–3pp of excess.

## Deliverables

- `docs/reports/edge-exhaust/pit-universe-delisted-2026-12-15.md` (report)
- `docs/reports/edge-exhaust/pit-universe-delisted-2026-12-15.json` (data)
- `scripts/vi-th-pit-universe-delisted.py` (reproducible computation)

## Verify

```
python3 scripts/vi-th-pit-universe-delisted.py   # regenerates the JSON
```

requires the gitignored lab data copied into the worktree
(`experiments/.../data/set_pit_stocks`, `data/vi-backtest`,
`data/vi-score`, `data/vi-th-pit-book/candidates.json`).

## Notes / follow-ups

- If Incapsula unblocks, `enum_set_filings.py --tickers <12 dark names>`
  could convert the bound into a true re-run.
- Commit `19091707417` on branch `dispatch/25691215-181051-...` (not pushed,
  per dispatch rules).

lessons:
- Dispatch worktrees lose prior-run caches: `data/vi-th-pit-book/` (views,
  candidates) lived only in the deleted prior worktree — rebuild via
  `--prepare-only`, but Yahoo ts caches under `data/vi-backtest/timeseries`
  must be re-fetched (~70 syms, ~5 min) since failed fetches write empty
  cache files that look "present".
- Yahoo timeseries coverage for Thai delistings is time-decayed, not
  binary: 2026 delistings (TTCL/MILL/SAM/THRE) still serve data; anything
  delisted before ~mid-2026 returns literally zero points.
- www.set.or.th Incapsula can hard-block an IP between runs (worked
  2026-12-13, 403 on 2026-12-15 even headed Chrome) — always re-probe before
  planning SET-API-dependent work.
- `selections`/`quarters` in vi-th-pit-book JSON are keyed/indexed by ENTRY
  date (first trading day ≥ score date), not the score date — map via the
  entry computation to join back to `pit_cand`.
