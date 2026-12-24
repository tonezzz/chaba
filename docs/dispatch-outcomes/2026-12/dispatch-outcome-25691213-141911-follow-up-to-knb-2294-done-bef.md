# Dispatch outcome — vi-paper-refresh-add-one-page-narrative-eb69aa (OPS-2303)

## What changed

- `scripts/vi-paper.py` — new `build_narrative()` + helpers, wired into
  `write_report()` (new optional `narrative` param). Every refresh `.md`
  now carries a "## Narrative — the quarter in plain words" section
  between the header bullets and the Selected-names table:
  - **What moved** — period + cumulative portfolio vs equal-weight TH
    universe, a per-holding table (period return since last refresh,
    ~THB moved, score Δ vs prior refresh in `ledger.scores`), and a
    biggest contributor/laggard line ranked by THB contribution.
  - **Thesis check** — per holding: score delta + forensic-flag
    fired/cleared/persistent sets diffed between the newest pair of
    `docs/reports/vi-flags-*.json`, ending in a
    strengthened / broadly intact / WEAKENED verdict.
  - **What to watch** — next quarter's results-due window
    (quarter-end + ~45d), each holding's most recent dividend event
    from the bar record's `divs`, and a macro line (BOT MPC / Fed /
    SET foreign flows).
  - **Kill-criteria status** — one line with trail/spearman streaks.
- `docs/reports/vi-paper-2026-12-13.md` — backfilled with the narrative
  rendered from the real stored JSON + ledger + freshly fetched bars
  for the 6 holdings, so Tony has a readable example now. The `.json`
  is byte-identical (verified: no diff).
- `docs/ssot/jobs/trading/2026-12-13-vi-paper-narrative.yml` — trail doc
  recording the design choice and edge cases.

## Design choice (runner's choice per spec)

Extended `vi-paper.py` report generation, NOT a pass in
`vi-paper-commit.sh`: the narrative needs in-memory refresh state
(period, marks, rows, bars_map) and the md is already committed by the
existing `docs/reports/vi-paper-*` pathspec — zero changes to the
commit helper or the systemd unit.

## Caveats / notes

- `vi-flags.py` has NO scheduled job — the narrative reads whatever
  `vi-flags-<date>.json` pair exists, prints the report date, and adds
  a staleness note when it isn't today. Flag fired/cleared deltas need
  two flags reports; with only one on disk holdings show active flags
  as "first flags baseline". Real deltas appear at the Q1-2027 refresh
  if `scripts/vi-flags.py` is run again before then.
- Baseline refresh (no prior scores) skips the delta table with an
  explanatory sentence instead of a table of dashes.
- First scheduled appearance: vi-paper-refresh timer
  2027-02-15 05:30 Asia/Bangkok.

## Verification

- `py_compile` clean; SSOT validation + ssot-optimize gate passed on
  commit (pre-commit hook).
- `build_narrative()` exercised with synthetic fixtures covering all
  branches (fired/cleared/persistent/no-flags/baseline) and against
  the real `vi-paper-2026-12-13.json` + `vi-flags-2026-12-13.json` —
  output inspected, renders ~1 page plain language.
- Live end-to-end refresh not run (cold fundamentals cache would take
  ~30-60min of Yahoo fetches; also same-day reruns are discouraged by
  the job runbook). The code path is identical to the tested one —
  `build_narrative()` is called unconditionally in `main()` before
  `write_report()`.

lessons:
- vi-flags.py has no systemd job — flag "fired/cleared" deltas in the vi-paper narrative depend on someone re-running it; the narrative surfaces the flags report date so staleness is visible.
- Regenerating a dated vi-paper report's .md from its stored .json + ledger is safe and cheap (bars fetch only for the ~6 holdings) — good way to backfill report-format changes without a full refresh.
- `total_return_since()` needs bars reaching back to the previous refresh date; period-return columns degrade to "—" on the first comparison refresh, handled explicitly.
