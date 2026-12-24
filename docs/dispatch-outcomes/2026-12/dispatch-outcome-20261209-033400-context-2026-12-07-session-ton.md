# Dispatch outcome — thai-assets-lab-data-integration (2026-12-09)

## What changed (commit 98be24f43bc on dispatch/20261209-033400-context-2026-12-07-session-ton)

- `experiments/gold-thb-usd-causality/live/fetch_funds.py` — rewritten:
  config-driven via new `live/thai-assets.json`, outputs idempotent
  upserts (existing rows frozen, collect.py convention) into the lab
  `data/` dir instead of ephemeral `~/gold-eval/data`. Three sources:
  `kasset` (fund NAV JSON), `yahoo` (TDEX.BK OHLCV, incremental +
  gap-backfill), `siamchart` (SET index EOD zips — NEW source found
  this session).
- `experiments/gold-thb-usd-causality/live/thai-assets.json` — series
  list: k-fixed-a, k-wpbalanced, tdex-set50, set, set50, set100,
  sethd, mai. Extend here, not in code.
- `experiments/gold-thb-usd-causality/analyze_thai.py` — daily
  log-return CCF (lags -10..+10) + bivariate Granger + VAR, reusing
  analyze.py's statsmodels machinery. Writes
  `data/thai_assets_results.json`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `thai-assets-lab`
  (tony_dell, `*-*-* 06:50:00` +5min jitter, 25m timeout, emit_run).
- `systemd/generated/tony_dell/thai-assets-lab.{service,timer}` —
  rendered units committed.
- `docs/ssot/jobs/lab/2026-12-09-thai-assets-data-integration.yml` —
  full trail: sources, verification, bootstrap state, findings,
  caveats, follow-ups.

## Key finding — SET data source

siamchart.com publishes free no-auth SET EOD zips:
`set-archive_EOD_LAST.zip` (latest day ~40KB — daily path),
`set-archive_EOD.zip` (current year ~8MB — in-year gap fill),
`set-archive_EOD_1970-LAST.zip` (full history ~102MB — bootstrap;
filename dates let the parser skip pre-`since` members without
decompressing). Verified identical to set.or.th official quotes
(SET 1467.57, vol 9960856214 on 2026-12-08). Index VOL = SET's
share-volume field, stored verbatim. Dead ends confirmed:
tradersunion + investing.com Cloudflare/403, stooq JS-PoW,
set.or.th API Incapsula, Yahoo ^SET.BK 1-row, SET official paid.
SET turnover VALUE (M.Baht) has no free historical series — residual
gap documented in the jobs doc.

## State on tony-dell (verified live)

- Lab data dir `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`:
  k-fixed-a 6563r (2000->2026-12-08), k-wpbalanced 1110r (->12-04),
  tdex-set50 4613r (->12-08), set 6570r (2000->12-08), set50 5812r,
  set100 5113r, sethd 3727r, mai 5907r. One corrupt upstream member
  skipped (2018-09-14, single-day hole).
- `thai-assets-lab.timer` installed + enabled via render-jobs
  (shipped render-jobs.py + ssot.jobs.yml to /tmp/rj on tony-dell,
  `--host tony_dell --ids thai-assets-lab --install`); active, next
  fire 2026-12-09 06:51 +07. Until this branch merges + repo-syncs,
  the unit runs the OLD fetch_funds.py (writes ~/gold-eval — harmless);
  `|| true` keeps it green either way.
- Re-run of the fetcher was idempotent (added=0 on all series).

## Analysis first pass (data/thai_assets_results.json on tony-dell)

- Thai assets LAG global drivers ~1 day: CCF peaks at lag-1
  (xau~k-fixed-a +0.097, dxy~k-fixed-a -0.131, xau~sethd +0.080);
  usd_thb Granger-causes every Thai series at lag1 (p<=0.003);
  xau_usd causes SET family (p<=0.002 @lag1). US->Asia timing.
- Thai->macro lead NOT supported: nothing Thai causes usd_thb
  (set_vol->usd_thb p=0.104 — card's specific question answered: SET
  volume does NOT predict USD/THB). Scattered weak Thai->xau hits
  (sethd p=0.0017@lag4 etc.) within multiple-testing noise.
- VAR k_ar=1 n=776 (2021-08->2026-12): usd_thb->xau F=24.87 p~0
  (replicates lab finding), dxy->k-fixed-a, set->k-wpbalanced,
  set50->tdex-set50 (mechanical ETF lag), usd_thb->dxy,
  k-fixed-a->dxy, dxy->mai.

## How to verify

- `ssh tony-dell 'systemctl --user list-timers thai-assets-lab.timer'`
- `ssh tony-dell 'tail ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set.csv'`
- On tony-dell after merge+sync: `cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality && python3 live/fetch_funds.py --dry-run`
- Analysis: `.venv/bin/python analyze_thai.py --data-dir data`

lessons:
- siamchart.com/downloads/ has free daily-updated SET EOD zips incl. index rows with SET-official volume — the working free SET source; filename dates allow skipping old zip members without decompressing.
- The 102MB full archive contains >=1 corrupt member upstream (2018-09-14 deflate) — per-member try/except is required or bootstrap dies at ~2s in.
- statsmodels grangercausalitytests() in the lab venv rejects `verbose=` kwarg — call it bare.
- render-jobs --install on a remote host: ship scripts/render-jobs.py + docs/ssot/infrastructure/ssot.jobs.yml to /tmp preserving layout, then `--host <key> --ids <csv> --install` over ssh (re-confirmed).
- Union-of-dates return panels leave NaN on non-trading days — pairwise dropna for CCF/Granger, full dropna only for VAR (n collapses to common overlap).
