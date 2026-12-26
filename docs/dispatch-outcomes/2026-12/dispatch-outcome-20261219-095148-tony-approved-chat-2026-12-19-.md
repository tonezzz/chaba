# Dispatch outcome — lab-book-advisory-overlay

## What changed

Built the advisory layer connecting the measured-but-disconnected
signals onto the My-Portfolio decision surface — descriptive context
only, explicitly NOT auto-trading.

- **`experiments/portfolio-snapshot/live/advisory.py`** (new,
  stdlib-only — the job runs system python3):
  - `gold_line()` — `~/gold-eval/watch_state.json` `state` dict quoted
    verbatim (sell_window/zone/floor/regime/usd_convert/usd_deadline —
    existing watch.py mechanics, re-stated not re-derived) plus
    XAU-THB/BG vs `floor_thb_bg` distance parsed from `snap` +
    `gold_position.json`. Stale flag >3h.
  - `flow_line()` — `set-foreign-trade.csv` → `net_int` → fz12/fz24
    z-scores replicating `flow_study.py build_flow()` in stdlib
    (trailing window incl. current, `min_periods=max(6,w//2)`, std
    ddof=1). Labels per spec: fz12>+1.5 "risk-on cyclicals",
    fz24<-1.5 "caution petrochem", else neutral. Stale >45d month-end.
  - `margin_line()` — `set_margin_credit_monthly.csv` Table-1: latest
    collateral/loan coverage + vs-prior + margin-loan MoM + n obs.
    Stale >75d month-end (publication-lag tolerant). Handles YYYYMM
    and YYYY-MM month formats.
- **`my_portfolio.py`** — `render()` appends `advisory.section()` as
  `== Advisory ==` before the Detail line, inside the existing sha1
  change-detection (no volatile timestamps in stable text; stale flags
  are static/day-granularity). Per-source failures degrade to
  `_unavailable_` bullets; whole-block failure to one bullet.
- **`ssot.jobs.yml`** — `portfolio-my-page` note updated (advisory
  rides the existing 30m job, no new timer); `thai-assets-lab` exec
  extended with `.venv/bin/python ../fdi-sector-impact/research/
  fetch_set_margin_accounts.py --latest 1` so Table-1 accrues daily.
  Rendered `systemd/generated/tony_dell/thai-assets-lab.service`
  committed (drift-gate clean for this unit).
- **Trail**: `docs/ssot/jobs/trading/2026-12-19-book-advisory-overlay.yml`.

## Data repair (found during audit)

`set_margin_credit_monthly.csv` (18 Table-1 obs) was gitignored data
that died with the original probe's dispatch worktree — it existed on
no host. Reseeded on tony-dell exec checkout via
`fetch_set_margin_accounts.py --backfill`: 216 pledged months + 18
credit months (2025-05..2026-10), matching the probe dataset.
`set-foreign-trade.csv` confirmed fresh thru 2026-11 (thai-assets-lab
06:50 daily).

## Result / verification

- Real-data run on tony-dell: `sell_window=off · zone=unknown ·
  floor=below · regime=neutral` + floor −2.2%; flow `fz12 -0.45 ·
  fz24 -0.06 → neutral`; margin `3.55x was 3.79x loan +2.3% MoM n=18`
  — all fresh, no stale flags.
- z-score implementation verified identical to pandas
  (`flow_study.build_flow` convention): −0.4533/−0.0599 both ways.
- Stale path tested with fake old timestamps: watch >3h, flow >45d,
  margin >75d all render `⚠stale`; missing sources render
  `_unavailable_` bullets; section never crashes the page.
- `render()` smoke: Advisory lands before Detail inside hashed body;
  sha1 stable across renders.
- grep-verify: no order/broker/sizing/execution code paths — reads
  JSON/CSV only.

## Post-merge actions needed

1. tony-dell repo-sync pulls the branch → next `portfolio-my-page`
   30m cycle posts the Advisory section once (sha1 changes).
2. Reinstall thai-assets-lab unit or margin accrual stays manual:
   `render-jobs.py --host tony_dell --ids thai-assets-lab` +
   `jobs-units-converge` on tony-dell after merge.

Pre-existing (not mine): jobs-render-drift still FAILs on
`screen-blank-seat.{service,timer}` and `jobs.idc03.yml` catalog —
unrelated drift already on master.

lessons:
- Gitignored `data/` CSVs produced inside dispatch worktrees die with
  the worktree GC — reseed on the job host (tony-dell exec checkout)
  before depending on them; `--backfill` collectors are idempotent.
- flow_study.py's FLOW_CSV points at fdi-sector-impact/data but the
  live copy on tony-dell is gold-thb-usd-causality/data — advisory
  checks both candidate paths.
- Margin Table-1 month column is YYYYMM (not YYYY-MM) — normalize
  before date math or staleness silently misfires.
- watch_state.ts updates every 30min even on weekends (watch.py falls
  back to Yahoo meta price), so >3h staleness is a real dead-watcher
  signal; keep stale markers static/day-granularity or the page's
  sha1 gate reposts hourly during outages.
- Changing an ssot.jobs.yml exec requires re-running render-jobs.py
  and committing systemd/generated/<host>/<id>.service or
  jobs-render-drift FAILs.
