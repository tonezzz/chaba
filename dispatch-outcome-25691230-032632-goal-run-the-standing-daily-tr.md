# Dispatch outcome — set-pump-watch-tracker (2026-12-30)

## What was done

Ran the standing daily tracker `experiments/gold-thb-usd-causality/live/set_pump_watch.py`
(KNB-3124 follow-up; normally fired by the `set-pump-watch` systemd timer on tony-dell at
18:45 ICT) from this dispatch worktree on tony-dell, using the exec checkout's venv
(`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv`) and its canonical
`data/` inputs via gitignored symlinks (`settrade_flow`, `set_dist_climax`,
`set_insider_sells.json`). The $DATA_DIR tier mirror was rejected as input: it lags —
its `settrade_flow/` stops at 2026-12-25 while the exec checkout has 2026-12-28 files,
and its `set_dist_climax/state.json` is a day stale.

## Result

- New report: `docs/reports/set-pump-watch-2026-12-30.{json,md}` (commit
  `69ed681b67e` on `dispatch/25691230-032632-goal-run-the-standing-daily-tr`, not pushed).
- Metrics: 3 holdings checked (BANPU, BLISS, WIN); 2 dist_climax events/5d (both MK —
  not held, so no HIGH flag); biglot 2026-12-28 (17 rows, 0 catalog hits);
  shortsales 2026-12-28 (228 rows, 0 catalog hits); insider map 74 symbols, 1 flagged.
- Flags: 1 INFO — `insider_sell_90d BANPU` (2 Form 59 exec sells, last 2026-11-17).
  0 HIGH. Per design, Telegram fired because a flag exists (same flag as the
  2026-12-29 scheduled run; it stays in the 90d window until ~mid-Feb).
- The script's built-in board-api heartbeat + flags comment posted to
  `set-pump-watch-tracker` at 03:28 (visible in card comms).

## Prior failure

Attempt on tony-omen exited 1 in ~4 min — that host lacks the exec-checkout data dir,
`.venv`, and `~/set-eval/set_positions_live.json` the script needs. This run landed on
tony-dell where all inputs are canonical.

## Verify

- `cat docs/reports/set-pump-watch-2026-12-30.md`
- `git show 69ed681b67e --stat`
- Card comms show the 03:28 heartbeat + flags lines.

Note: the 18:45 ICT timer will run again tonight and rewrite
`set-pump-watch-2026-12-30.*` with post-close data — same filename, benign overlap.

spec_coverage:
  - item: "Run the standing daily tracker for set-pump-watch (holdings x dist_climax, settrade biglot/shortsales x manip catalog)"
    status: done
    note: "live/set_pump_watch.py executed 03:28 ICT; all four legs evaluated"
  - item: "Generate daily report under docs/reports/set-pump-watch-YYYY-MM-DD.md"
    status: done
    note: "docs/reports/set-pump-watch-2026-12-30.{md,json} committed 69ed681b67e"
  - item: "Telegram fires only on flags"
    status: done
    note: "script gates TG on flags; 1 INFO flag present so TG fired per design, no all-clear send"
  - item: "Report at set-pump-watch-2026-12-29.md (or current date) with accurate metrics"
    status: done
    note: "current-date report 2026-12-30 produced; metrics verified against exec-checkout inputs"

lessons:
  - "set-pump-watch dispatch must land on tony-dell — the script needs the exec checkout's data/, .venv, and ~/set-eval positions; tony-omen/other hosts fail fast (prior exit=1)."
  - "The $DATA_DIR tier mirror lags canonical exec-checkout data: settrade_flow stopped at 12-25 and set_dist_climax/state.json was a day stale — for same-day freshness on tony-dell, symlink the exec checkout's data/ entries instead."
  - "Worktree data/ dirs can hold gitignored symlinks into the exec checkout safely — script resolves DATA relative to __file__, reports still land in the worktree."
