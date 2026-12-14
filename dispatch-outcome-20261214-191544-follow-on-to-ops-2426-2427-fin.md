# Dispatch outcome — set-timing-overlay-variant-bovespa-msci-928c46

Card: `set-timing-overlay-variant-bovespa-msci-928c46` (follow-on to
OPS-2426/OPS-2427). Branch `dispatch/20261214-191544-follow-on-to-ops-2426-2427-fin`,
commit `7a5a898c0e7` (committed, NOT pushed — merge-sweep lands it).

## What changed

- `experiments/gold-thb-usd-causality/live/set_timing_overlay_paper.py`
  (new): mark-only paper variant. Base = `set_sector_paper.py
  --regime6m` rules verbatim (fine-sector mom12 top-tercile EW, flat
  when SET trailing-6m <= 0). ONE pre-registered overlay: at each
  month-end rebalance, `invest = regime_up AND comp_21d > 0` where
  comp_21d = trailing-21-SET-day mean of the EW daily return of
  {bovespa, msci_em, ftse} — the wave-2 Phase-D joint survivors —
  ffilled <=5d onto the SET calendar (same alignment as
  `research/global_markets_wave2.py`). Composite can veto a month,
  never resurrect one. Each row carries `eq` (overlay), `base_eq`
  (un-overlaid base), `bench_eq` (SET buy-hold), `ew_eq` (EW-all-PIT);
  0.15% x |dw| cost identical to sibling ledgers. `--series` flag
  allows restricted composites (sensitivity, not search).
- `docs/ssot/infrastructure/ssot.jobs.yml`: new `set-timing-overlay-paper`
  job — tony_dell, monthly `*-*-02 07:50`, persistent, 10m timeout.
  Exec chains `fetch_global_indexes_wave2.py --only bovespa,msci_em,ftse`
  (`;`-chained so fetch failure never blocks the ledger) then the
  full-history `global-overlay` tag and forward-only
  `global-overlay-oos` tag (`--from 2026-12-14`, same pilot start as
  `sector-mom12-oos`).
- `systemd/generated/tony_dell/set-timing-overlay-paper.{service,timer}`:
  rendered via `scripts/render-jobs.py --host tony_dell --ids
  set-timing-overlay-paper` (committed = install-evidence file).
- `docs/reports/set-timing-overlay-2026-12-14.md`: full comparison +
  honest verdict + reproduce commands.

## Result (honest)

In-sample 2007-01 -> 2026-12, 239 monthly marks, cost 0.15%:

| book | total | CAGR | Sharpe | maxDD |
|---|---|---|---|---|
| overlay | +206.9% | 5.81% | 0.53 | -35.6% |
| base (regime6m) | +358.3% | 7.97% | 0.55 | -44.1% |
| SET buy-hold | +119.6% | 4.04% | 0.30 | -55.7% |

**No in-sample edge vs base.** Overlay vetoed 98/239 months (41%);
the 54 vetoes that mattered (base would have been invested) averaged
**+0.93%/month for the book** — the composite's negative sign did not
coincide with bad months at the monthly horizon. Overlay gave up
~151pp cumulative return for ~8pp drawdown improvement at slightly
lower Sharpe. Per the card constraint the ledger ships anyway —
forward OOS (`global-overlay-oos`, first eligible month-end ~2026-12-31)
is the real test; the daily next-day edge documented in OPS-2426/2427
does not transfer to a monthly confirmation gate in-sample. Base
choice documented in script docstring + report (sector base over
set_paper_trade: H-B studied global regimes on this exact strategy;
monthly cadence survives the 0.15% cost convention where a daily
overlay could not).

## Data / verification

- Worktree `data/` (gitignored): rsync'd set.csv, set_pit_sectors.csv,
  set_pit_stocks/ (295 files) from tony-dell exec checkout; fetched
  bovespa/msci_em/ftse via `fetch_global_indexes_wave2.py --only`
  (Yahoo; bovespa 6429 bars from 2001, msci_em 5955 from 2003, ftse
  6557 from 2001 — all >= wave2 MIN_BARS).
- Base replication check: `base_stats` reproduces the known-good
  sector ledger exactly (+358.3% / Sharpe 0.55 / 239 rows).
- Seeded to tony-dell: 3 predictor CSVs -> lab `data/`; in-sample
  ledger+summary -> `~/set-eval/paper/` (`global-overlay-oos` prints
  `no rows` until December's month-end completes — expected, same as
  `sector-mom12-oos`).
- Ran on idc02 with /tmp/vi-venv (pandas 3.1.2 — same version as
  tony-dell's lab .venv); script runtime ~6s.

## Not done / follow-ups

- **Install pending merge**: card has NO `done_when` install-evidence
  checks (kanban-act will hold it in review). After merge-sweep lands
  this and chaba-repo-sync pulls to tony-dell, run
  `python3 scripts/render-jobs.py --host tony_dell --ids
  set-timing-overlay-paper --install` (or let the usual install pass
  do it). First timer fire 2027-01-02 07:50+07.
- ftse.csv carries a Sunday-dated 2026-12-14 Yahoo row (volume=0) —
  post-dates all current data, harmless to history; noted for the
  wave2 fetcher owner if it recurs.
- Daily-frequency variant (composite as day-level de-risk) was
  deliberately NOT built: ~38-43bps next-day edge cannot survive
  0.15%/side daily switching; documented in the report as the
  likely-negative-EV alternative.

lessons:
- ssot.jobs.yml append at a stable anchor merges clean even when the
  worktree is ~46 commits behind — check `git diff HEAD...origin/master
  -- <file>` before worrying about merge-sweep conflicts.
- pandas 3.1.2 is the lab venv version on both idc02 (/tmp/vi-venv) and
  tony-dell — scripts written for pandas 2.x idioms ran clean; verify
  with the actual venv, not assumptions.
- Yahoo wave2 CSVs are NOT on tony-dell (OPS-2427 data stayed in its
  dispatch worktree, gitignored) — any job consuming them must chain
  `fetch_global_indexes_wave2.py --only <series>` or seed the CSVs.
- A `--from` pilot date after the last COMPLETE month-end yields an
  empty OOS ledger by design (`no rows`) — expected state, not a bug;
  first real OOS row lands the run after the next month-end.
- Card without `done_when` install-evidence checks: job cards still
  need `render-jobs.py --install` post-merge or kanban-act holds them
  in review — say so explicitly in the outcome.
