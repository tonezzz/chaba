# Dispatch outcome — set-all-universe-expand (attempt 3)

## What changed

Prior two attempts died on provider rate-limit before doing any work; this
run delivered the repo-side build. Per Tony's 2026-12-13 scope decision on
the card ("include EVERYTHING — expand on to other trade set provides
too, just for curiosity"), the original SET+S-only filter was replaced by
securityType-tiered cadence:

- **NEW `experiments/gold-thb-usd-causality/live/set_universe_sweep.py`** —
  weekly sweep that (1) fetches `/api/set/stock/list?lang=th` through the
  same warmed-xvfb Incapsula session as `fetch_set_bulk.py`, appends the
  raw payload to `data/set50_factsheets/universe/<YYYY-MM-DD>.json`
  (append-only survivorship-drift timeline) plus a `<date>.tiers.json`
  sidecar with tier counts/by-type/by-market; (2) classifies every
  instrument: tier1 = `data/set50_stocks` csv tickers (skipped — daily
  chain owns them); tier2 = securityType S/P operating cos (~937 incl.
  SET100, which the daily chain does NOT cover) → 7 reduced endpoints
  (fin bs/is/cf, ratio, highlight, submission, latest_full); tier3 =
  all other types (V/F/X/W/L/Q/U — funds, ETFs, warrants, isIFF, MAI,
  foreign listings) → 2 probe endpoints (latest_full + overview) for
  curiosity coverage. Resumable per-file: JSONs <6d old skipped, HTTP
  404/410 writes a `.fail` marker (6d TTL) so dead endpoints don't retry
  weekly; challenge/5xx stay unmarked and retry.
- **`fetch_set_bulk.py`** — files phase gated to tier-1 + tickers whose
  `factsheet_submission.json` shows a filing date within 10 days
  (`files_scope()`/`newest_submission_date()`); required now that `api/`
  will hold ~900 tickers (otherwise the files phase would attempt
  weblink zips for the whole universe — many GB). Playwright import made
  lazy so the classifier runs without a browser (`--dry-run`,
  `--from-snapshot`).
- **`parse_set_factsheets.py`** — verified already universe-aware (globs
  `api/<T>/*.json`); no change needed.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new `set-universe-sweep`
  job, host tony_dell, `Sun *-*-* 11:00` (after set-factsheet-harvest
  09:00+1h, before the 18:30 daily collect), timeout 3h, emit_run,
  persistent. Rendered `systemd/generated/tony_dell/set-universe-sweep.
  {service,timer}` + regenerated `docs/ssot/generated/jobs.tony_dell.yml`.
  Also committed previously-unrendered `vi-eval-refresh` units (declared
  job, render drift).
- **`docs/ssot/jobs/experiments/2026-12-15-set-universe-sweep.yml`** —
  design/runbook/install trail.

## Verified

- `render-jobs.py --check`: OK 499 jobs, 8 hosts; pre-commit SSOT
  validation + optimize gate passed.
- `set_universe_sweep.py --from-snapshot` on a synthetic 12-symbol
  universe: S/P → tier2 (6), V/W → tier3 (6). Correct.
- `files_scope()` unit-checked with a temp tree: tier-1 csv + fresh-
  submission ticker included; old-submission and no-submission tickers
  excluded.
- Commit `7de16079344` on `dispatch/20261215-110603-goal-fundamentals-valuation-co`.

## NOT verified / gaps

- Live Incapsula-gated fetch needs the tony-dell xvfb session — first
  real run happens on the timer after install. `stock/list` response
  shape is handled defensively (securitySymbols/data/result + common
  key spellings) but untested against the live payload.
- Units are declared+rendered but NOT installed (dispatch worktree
  can't reach tony-dell systemd). Install path: merge → repo-sync →
  ansible `jobs-units-converge` (jobs_units_apply=true) or
  `render-jobs.py --host tony_dell --install`. Until then
  jobs-render-drift will flag the declared-but-uninstalled unit —
  expected for job cards; card stays in review per the job-card gate.
- Tier counts (~937 tier2, ~3,100 tier3) come from the 2026-12-13 probe
  in card comms, not a fresh fetch.

## Lessons

- fetch_set_bulk.py's top-level `from playwright.sync_api import ...`
  made the module unimportable off-vbv; lazy-import inside the phase
  functions fixed it and lets classifiers run browser-free.
- The files phase must be ticker-gated BEFORE the universe sweep lands —
  collect_manifest scans every api/<T>/ dir, so ~900 tickers would have
  meant mass weblink zip downloads.
- SET100 members are in neither the daily price dir nor covered daily —
  the sweep's tier2 catches them weekly; expanding the daily chain to
  set100_stocks is a separate decision.
