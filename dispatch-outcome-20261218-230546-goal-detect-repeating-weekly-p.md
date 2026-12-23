# Dispatch outcome — xau-fx-weekday-coverage-guard

## What changed

`experiments/gold-thb-usd-causality/collect.py` — added `weekly_hole_check(fname, rows)`,
called at the end of `merge_series` after `write_csv` (runs on the merged row set, so it
also evaluates dry-run merges). Implements spec option 2 (per-weekday ISO-week presence
bitmask) with one refinement the spec left to the implementer:

- The series' *expected* Mon–Fri weekday set is learned from the ~26 ISO weeks older than
  the trailing 8 (`WEEK_GUARD_BASE_WEEKS`/`TRAIL_WEEKS`), requiring presence in >=60% of
  baseline weeks (`need = ceil(0.6*n)`, floor 3). This keeps non-daily/partial-week series
  quiet instead of warning on weekdays they never traded.
- WARN (stderr, same channel as REJECT/WARN guards) when an expected weekday is absent in
  >=4 (`WEEK_GUARD_MIN_ABSENT`) consecutive of the trailing 8 complete ISO weeks *while
  sibling expected weekdays are present* — a wholly empty week is a gap owned by
  `first_gap_start`/the stale guard, not a weekly hole. Current incomplete ISO week is
  excluded so a Monday-morning run can't false-trigger.
- Only Mon–Fri are checked. Verified live: `xau_usd.csv` carries 1400+ sporadic Sat/Sun
  GC=F session bars while `xau_usd_ohlc.csv` (same symbol/fetch) has zero — weekend
  coverage is a source artifact, not a trading-week pattern; checking it false-positives.
- Warn-only, no auto-repair — FRED fill/recon for FX pairs (landed 6f6667a/7b48888) is
  unchanged and runs before this check.

New test: `tests/test_collect_weekly_hole.py` — 5 cases (weekly hole warns; 1- and
2-week holiday gaps tolerated; clean series quiet; Monday-only weekly series quiet;
short history skips).

## Result / verification

- `python3 -m pytest` unavailable in this env; ran the test module via a manual
  importlib harness — 5/5 PASS.
- Direct `weekly_hole_check` on all 4 real CSVs in the worktree: quiet.
- Full `python3 collect.py --dry-run` against live Yahoo+FRED (all 15 SERIES + 8
  FRED_SERIES): zero `weekly hole suspect` WARNs, zero ERRORs. (Pre-existing >15%
  tick WARNs on vix/gdx/hg are unrelated old behavior.)
- Commit: `1b1401462d7` on `dispatch/20261218-230546-goal-detect-repeating-weekly-p`
  (not pushed, per dispatch rules).

## How to verify later

- `python3 experiments/gold-thb-usd-causality/collect.py --dry-run 2>&1 | grep "weekly hole"`
- Re-run `tests/test_collect_weekly_hole.py` under pytest on a host that has it.

lessons:
- GC=F Yahoo daily bars sporadically include Sat/Sun session bars (xau_usd.csv has 1400+;
  the OHLC twin fetched from the same symbol has zero) — any weekday-coverage logic must
  scope to Mon-Fri or it false-positives on weekend "holes".
- This worktree has no pytest/.venv — tests/test_*.py modules can still be exercised via
  importlib.util.spec_from_file_location + calling test_* functions directly.
- collect.py --dry-run in a sparse worktree bootstraps every missing series at full
  12y history (~113k rows fetched) — fine for guard verification but slow; grep stderr
  for 'weekly hole'/'ERROR' rather than reading the whole stream.
