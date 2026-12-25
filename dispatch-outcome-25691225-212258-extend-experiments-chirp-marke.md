# Dispatch outcome — tfex-options-chain-collect

Card: `tfex-options-chain-collect` (OPS-3368) · Branch: `dispatch/25691225-212258-extend-experiments-chirp-marke` · Commit: `6da9b81172e`

## What changed

- **`experiments/trading-strategy-eval/collect_tfex_options.py`** (new, stdlib-only) — daily TFEX SET50
  options collector extending the `chirp-market-pilot/fetch_tfex_s50.py` session-cookie +
  `x-client-uuid` pattern:
  1. `GET /api/set/tfex/marketlist/TXI_O/options-trading` → raw chain snapshot (all months/strikes/C/P,
     vol, OI, ATM, per-contract delta/gamma/theta/vega + IV — all present in payload, verified live).
  2. `GET /api/set/tfex/series-search/series` → enumerates every TFEX series incl. inactive.
     **Deviation from spec:** used `series` instead of `active-series` — the active-series endpoint
     ignores its filter params and returns only active rows anyway; `series` is a strict superset in
     one call and exposes `first/lastTradingDate` + `active` needed for delta math. Client-side filter
     keeps `SET50_OEC`/`SET50_OEP` (options) + `SET50_FC` (futures).
  3. Per-series `historical-trading` delta append: watermark in `state.json`, first run backfills to
     listing bounded by retention floor (2024-12-20). **Scope extension:** still-listed *expired*
     option series (~276) and expired futures (6) are also collected — once each, then marked
     `complete` — because their remaining in-window history rolls out of the ~2y retention forever.
     Steady state stays ~166 calls/day.
  4. SET50 futures front-month continuous rebuilt from accumulated per-contract files, max-volume
     roll (same rule as `fetch_tfex_s50.py`) → `s50_front_month.csv`.
  5. Output under `experiments/gold-thb-usd-causality/data/tfex/options/` (gitignored; canonical on
     tony-dell exec checkout → nightly-mirrored into the shared data tier, same convention as
     `collect_settrade_flow.py`/`collect_set_intraday.py`): `<YYYY-MM-DD>/{chain.json, series/*.jsonl,
     futures/*.jsonl, s50_front_month.csv, manifest.json}` + accumulated `series/`, `futures/`,
     `state.json`. Manifest written last = completion marker; clean manifest skips same-day re-runs,
     manifest-with-errors self-heals.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new job `tfex-options-collect`: host `tony_dell`,
  `on_calendar '*-*-* 18:40:00'` ICT (inside the 17:45–18:45 window, after ~18:30 finalization),
  `persistent: true`, `timeout: 10m`, `emit_run: true`.
- **`systemd/generated/tony_dell/tfex-options-collect.{service,timer}`** + **`docs/ssot/generated/
  jobs.tony_dell.yml`** — rendered via `render-jobs.py --host tony_dell` + `render-jobs-catalog.py`
  (pre-commit drift gate required the catalog regen).
- **`experiments/trading-strategy-eval/README.md`** — Files bullet + "TFEX options collector" section
  documenting layout and the ~2y rolling retention floor (collector IS the archive).
- **`docs/ssot/jobs/trading/2026-12-25-tfex-options-collector.yml`** — decision/runbook trail.

## Verification (live, this worktree, 2026-12-25 ~21:30 ICT)

- Subset run (`--symbols` 2 options + 2 futures): chain saved (160 contracts, 4 months, ATM 1000),
  deltas + front-month written; clean-manifest re-run skipped; `--force` re-run appended **0 rows**
  (date-dedupe verified).
- **Full first-run backfill completed**: options 436/436 series → **27,652 rows**, 0 errors; futures
  12/12 → **1,380 rows**, 0 errors. Spot checks: expired `S50M26C1000` = 90 rows covering its full
  listed life 2026-02-11→2026-06-29 marked `complete`; active `S50Z26C1000` = 120 rows →2026-12-24.
  Front-month: 361 rows 2025-06-27→2026-12-24 with clean quarterly rolls (M26→U26→Z26).
- Row counts sane vs chain OI: per-series `oi`/`volume` fields populated; chain snapshot's 160
  contracts match the 160 active option series enumerated.
- `render-jobs.py --check` OK (579 jobs); `jobs-render-drift.py --repo-only` 7 ok / 0 fail.

## Pending (post-merge, standard job-card path)

- Merge to master happens at dispatch close-out (not pushed per dispatch rules).
- Unit install on tony-dell goes through `jobs-units-converge` after merge + `chaba-repo-sync`
  (dispatch close-out does not install units). First scheduled fire: **2026-12-26 18:40 ICT** —
  it will perform the same ~450-call backfill on the exec checkout (~6 min, inside the 10m timeout).
- **Card lacks `auto_done_when` install evidence** (no `file_exists` on the committed timer +
  `service_active` check in the spec) — kanban-act will hold the card in review until
  `tfex-options-collect.timer` is actually active on tony-dell and a first run lands rc=0
  (or a documented reason it hasn't fired). Flagging per the job-card rule.

## spec_coverage

- item: "Extend fetch_tfex_s50.py pattern (cookies + x-client-uuid) into a daily job under experiments/trading-strategy-eval/"
  status: done
  note: collect_tfex_options.py reuses the proven session/get_json pattern verbatim; lives in trading-strategy-eval.
- item: "GET options-trading -> save raw JSON snapshot (full chain, vol/OI/ATM/Greeks/IV)"
  status: done
  note: <date>/chain.json raw payload; verified Greeks+IV present per contract.
- item: "GET series-search/active-series -> enumerate active S50 series"
  status: done
  note: used series-search/series superset (active-series ignores filter params); active flag honored; expired-series extension documented.
- item: "per-series historical-trading delta append; first-run backfill to listing"
  status: done
  note: 436 option + 12 futures series, watermark state, 27.6k+1.4k rows, 0 errors.
- item: "ALSO collect SET50 futures front-month continuous (s50_front_month.csv pattern)"
  status: done
  note: s50_front_month.csv rebuilt max-volume-roll, 361 rows, correct quarterly rolls.
- item: "dated JSONL/CSV under data/tfex/options/YYYY-MM-DD/ + manifest; skip-if-exists"
  status: done
  note: dated dir holds chain/deltas/front-month/manifest; clean-manifest skip + --force verified.
- item: "register job in ssot.jobs.yml (tony_dell, 17:45-18:45 ICT, ~10m, emit_run)"
  status: done
  note: tfex-options-collect @18:40 ICT persistent emit_run; units rendered + drift-clean.
- item: "job declared + merged"
  status: partial
  note: declared + committed on dispatch branch; merge lands at close-out (no push per dispatch rules).
- item: "first live run verified (files land, row counts sane vs chain OI)"
  status: done
  note: full backfill verified live in worktree; scheduled first run on exec checkout pending unit install (documented above).
- item: "README note on retention floor (~2y expiry — collector IS the archive)"
  status: done
  note: trading-strategy-eval/README.md 'TFEX options collector' section.

## Lessons

- `series-search/active-series` silently ignores filter params — `series-search/series` is the real
  enumeration endpoint (superset, one call, carries active flag + trading dates).
- TFEX option series are per-strike-per-month symbols (S50Z26C1000); `active-series`/`series` list
  ~160 active + ~276 expired option series — expired ones still serve in-window history, so
  collect-once-then-complete captures ~6 extra months for free.
- Chain snapshot (`options-trading`) DOES carry per-contract Greeks + IV — richer than the
  historical-trading endpoint (OHLCV only); archive both.
- ssot.jobs.yml changes need BOTH `render-jobs.py --host <h>` AND `render-jobs-catalog.py` before
  commit — the pre-commit drift gate checks the generated jobs.<host>.yml catalog too.
- jobs-render `on_calendar` is host-local time — tony_dell is ICT, so `18:40:00` = 18:40 ICT.
