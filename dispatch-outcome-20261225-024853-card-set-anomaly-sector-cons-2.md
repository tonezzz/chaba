# Dispatch outcome — set-anomaly-scan-r1-distinct-symbols (OPS-3265)

Card: `set-anomaly-scan-r1-distinct-symbols`
Dispatch: `20261225-024853-card-set-anomaly-sector-cons-2` on con01
Commit: `658f634f667` on `dispatch/20261225-024853-card-set-anomaly-sector-cons-2`

## What changed

R1 `sector-momfit-cluster` in
`experiments/gold-thb-usd-causality/live/set_anomaly_scan.py::eval_anomalies()`
counted gainer-**entries** per sector over the trailing 7d window, so a
single momentum runner re-qualifying in the top-25 on consecutive runs
satisfied `n>=3`. SOLAR in CONS on 2026-12-22/23/24 (+3.1%/+9.4%/+11.4%)
fired `set-anomaly-sector-cons` as "3 momentum-fit gainers across 3
runs" although all three entries were the same stock; THRE/INSUR showed
the identical shape on the same scan (4 entries, 1 symbol).

- `eval_anomalies()` now builds `sec_syms` (distinct symbol set per
  sector) alongside `sec_counts`/`sec_dates`, and the trigger requires
  `>= CLUSTER_MIN_NAMES` (=2) distinct symbols on top of the existing
  `>=3` entries and `>=2` run-dates gates. Missing `symbol` keys are
  not counted (conservative — can't prove distinctness).
- Evidence string now reports entry count **and** distinct-symbol
  count: `"9 momentum-fit (mom6>0) gainer-entries (8 distinct symbols)
  in sector ENERG across 3 runs since 2026-12-17"`.
- Rule text updated in the module docstring, the report JSON
  `anomalies.rules` block, `docs/ssot/jobs/trading/2026-12-18-set-anomaly-scan.yml`
  (`anomaly_rules:`) and `docs/ssot/infrastructure/ssot.jobs.yml`
  (set-anomaly-scan `note:` — reworded to avoid an apostrophe that
  broke the single-quoted scalar; `render-jobs.py --check` OK, 576 jobs).

## Regression test (new)

`tests/test_set_anomaly_scan.py` — loads the scan module by path
(repo `tests/` convention: importlib + unittest, synthetic fixtures,
no network/board-api). 8 cases, all passing under a scratch venv
(pandas 3.1.2 / numpy 2.5.5 / pytest 9.2.0 — con01 hosts have no
experiment venv; the job itself runs on tony-dell):

- `test_single_name_three_runs_does_not_fire` — the SOLAR/CONS bug
  shape: 3 runs × same symbol → no `sector-cons` trigger.
- `test_single_name_many_entries_does_not_fire` — THRE/INSUR 4×1.
- `test_two_names_three_runs_still_fires` — AAA d22+d24, BBB d23 →
  `sector-cons` fires; evidence asserts "2 distinct symbols".
- Boundary guards: <3 entries, single run date, mom6<=0 (dead-cat),
  UNKNOWN sector, stale runs outside the 7d window.

## Real-data verification

Reconstructed the eval input from the committed scan reports
(`docs/reports/set-anomaly-scan-2026-12-21..24.json` top_gainers)
and ran the patched `eval_anomalies()` for asof 2026-12-24:

- **Dropped:** `sector-cons` (SOLAR ×3, 1 name), `sector-insur`
  (THRE ×4, 1 name).
- **Still fire (genuine breadth):** energ 8 names/9 entries, trans 4/8,
  bank 6/8, food 4/7, prop 4/4, comm 3/3, fin 3/3.

DONE-WHEN satisfied: synthetic 3-run single-name cluster does NOT
trigger R1; 2-name/3-run cluster still does.

## Notes / non-goals

- The already-filed `set-anomaly-sector-cons` and
  `set-anomaly-sector-insur` cards are false positives of the old
  rule — left for the sweep/board to adjudicate (the eval verdicts
  already exist: no new tradeable edge, dead-cat leg REJECTED).
- `research/set_sector_momfit_cluster_eval.py` uses a different
  construction (>=3 momfit gainers *same day* per sector, then repeat
  cluster-days within 7d) — inherently multi-name per day, not affected
  by this bug; untouched.
- Effect lands on the next scheduled run after merge + tony-dell exec
  checkout sync (`chaba-repo-sync.timer`); no deploy needed — the job
  execs the checkout's working tree.

## How to verify

- `git show 658f634f667` — the fix + test + SSOT doc updates.
- `/tmp/scan-test-venv/bin/python -m pytest tests/test_set_anomaly_scan.py -v`
  (needs pandas+numpy; any venv with them works — e.g. tony-dell's
  experiment `.venv`).
- `python3 scripts/render-jobs.py --check` → `OK 576 jobs, 8 hosts`.
- Replay: load `set_anomaly_scan.py` via importlib, feed
  `eval_anomalies(run, {"runs": [...]}, "2026-12-24")` synthetic runs —
  see the test file for the exact shapes.

spec_coverage:
  - item: "Fix eval_anomalies(): track distinct symbols per sector — require >=2 distinct names (or distinct-name-days)"
    status: done
    note: "sec_syms set added; trigger now requires len(sec_syms)>=CLUSTER_MIN_NAMES(2) plus existing >=3 entries / >=2 dates gates; evidence + rule text updated."
  - item: "Add a regression case to the scan tests"
    status: done
    note: "tests/test_set_anomaly_scan.py (new — no prior scan tests existed): 8 synthetic cases incl. the SOLAR/CONS single-name shape and the 2-name/3-run positive."
  - item: "DONE WHEN: synthetic 3-run single-name cluster does NOT trigger R1, and a 2-name/3-run cluster still does"
    status: done
    note: "Both asserted in tests and re-verified against real 12-21..24 scan-report history (CONS/INSUR drop, 7 multi-name sectors still fire)."

lessons:
  - "ssot.jobs.yml job `note:` fields are single-quoted YAML scalars — an apostrophe (don't) silently breaks the file; reword or double the quote."
  - "con01 dispatch worktrees have no pandas/numpy anywhere (no experiment .venv) — `python3 -m venv /tmp/x && pip install pandas numpy pytest` takes ~1min and is enough to run scan-module unit tests via importlib."
  - "R1 sector-momfit-cluster counts TOP-25 gainer entries, not distinct stocks — when auditing past triggers, reconstruct members from committed docs/reports/set-anomaly-scan-*.json top_gainers (symbol+sector+stock_mom6m_pct are all there)."
  - "The same single-name-repeat flaw had already filed set-anomaly-sector-insur (THRE x4) alongside cons — scan for sibling false-positive cards when fixing recurrence rules."
