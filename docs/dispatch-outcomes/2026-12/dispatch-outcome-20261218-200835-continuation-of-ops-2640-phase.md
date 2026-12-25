# Dispatch outcome — OPS-2640 Phase 2: intraday tracking for the SET daily loop

Card: `daily-trading-loop-phase-2-intraday-trac-d39c3e`
Branch: `dispatch/20261218-200835-continuation-of-ops-2640-phase` (1 commit, not pushed)

## What changed

**`experiments/trading-strategy-eval/daily_loop.py`** — new `track` mode
(~+600 lines) alongside `brief`/`reconcile`:

- Marks every open plan position — real journal positions (status=open
  after `_fold_journal`) plus open plan-bridge episodes — against the
  live session from `data/set_intraday/<sym>_bk_1h.csv`.
- `_refresh_intraday` tops up JUST the tracked names + `^SET.BK`/`^MAI.BK`
  through `collect_set_intraday`'s own `fetch_chart`/`merge_csv` (the
  archive only refreshes at 17:15, so track self-fetches; ~12 Yahoo
  requests per run, same append/dedupe convention as the collector).
- Per-position intraday row: mark/mark_ts (ICT), prev-session close,
  `unrealized_pct` vs entry, `day_ret_pct`, and for bridges
  `fill_vs_assumed_pct` vs `_eod_close_before` (date-filtered EOD close
  — the price the plan was written against).
- Deviations (material): |unrealized| >= 5%, |day move| >= 4%,
  |fill-vs-assumed| >= 2%, any invalidation hit — bridge `exit_rule`
  `px<sma200` at the fresh mark, and plan conditioners that can flip
  intraday (MAI px<SMA200, SET mom6_126d<=0) via `regime_postclose`,
  evaluated ONLY on fresh overlays (`close_source=set_intraday_1h`).
- Every check appends a deduped `kind=track` journal record
  (`daily-loop:track:<date>:<slot>`, first run wins) + fresh-only
  marks.jsonl rows (verbatim dedupe on date/sid/ticker/slot/mark_ts/
  close/source) + journal wiki refresh.
- ChabaGold TG (`_tg_send`) + `/publish` fire ONLY on material
  deviation AND only when the material signature set changes —
  episode throttle in `loop_state.json["track"]["alert"]`, sig =
  sha256 of sorted categorical keys with escalation bands
  (unrealized 5/10, daymove 4/7) so worsening re-alerts, persisting
  doesn't. Quiet checks reset alert=null. Idempotency key
  `daily-track:<day>:<slot>:<sig|quiet>`. `state.json` untouched.
- `main()`: `track` mode, `--slot {midday,close}` (default derives
  from ICT hour, <14 -> midday), `--no-fetch` flag.

**`experiments/trading-strategy-eval/shadow_alerts.py`** —
`render_journal_page` gains an "Intraday tracking" section (last 6
track records + latest deviations).

**`docs/ssot/infrastructure/ssot.jobs.yml`** —
`trading-daily-track-midday` (OnCalendar `*-*-* 12:45:00`) and
`trading-daily-track-close` (`*-*-* 16:00:00`), host tony_dell,
persistent, timeout 10m, `condition_path` on daily_loop.py. Exec guards
on `track --help` rc=0 so pre-merge fires skip cleanly (condition_path
only checks the file exists — it does, from Phase 1, without track).
Rendered units committed under `systemd/generated/tony_dell/`
(render-jobs --check: 522 jobs OK).

**`docs/ssot/jobs/trading/2026-12-18-daily-trading-loop-phase2-intraday-track.yml`**
— runbook (architecture, thresholds, throttle, verification, followups).

## Verification

- `py_compile` clean on both edited files; `render-jobs.py --check` OK.
- Synthetic fixture (`/tmp/make_track_fixture.py`, ~740 bdays EOD +
  hand-built 1h bars): all deviation classes fired (unrealized +6.0%,
  day-move +6.0%, MAI bridge+plan invalidation px<sma200, fill-quality
  under threshold); rerun deduped journal (appended=0) and throttled
  alert (same sig -> fire=false); quiet fixture -> material=false,
  publish skipped, alert reset; marks verbatim-dedupe confirmed.
- Fixture caveat fixed during verification: `load_mai` dropna's ~226
  warmup rows, so `regime_postclose`'s SMA200 recompute needs >200
  post-dropna rows — fixture extended to ~740 bdays (production
  mai.csv since 2002 is far deeper; not a code bug).
- **Live on tony-dell** ~20:30 ICT via scratch stage
  `~/set-eval/track-stage/` (exec checkout untouched; LIVE symlink
  preserves the `gold-thb-usd-causality/live` resolution):
  `track --slot close` rc=0 — `daily-loop:track:2026-12-18:close`
  appended to production journal.jsonl, plan_checks=6 all clean,
  refresh pulled 42 rows each for ^SET.BK/^MAI.BK (added=0, collector
  already current), material=false -> publish skipped + no ChabaGold
  (quiet honored), wiki revid 2066 pushed WITH the new section,
  loop_state.json["track"] recorded. Live journal currently has ZERO
  open positions (all neglect-liquidity entries closed 2026-12-14
  strategy-retired) so marks_appended=0 — the marks/deviation-alert
  path is synthetic-verified until a position re-opens.
- **Timers active on tony-dell**: `trading-daily-track-midday.timer`
  (next 2026-12-19 12:49 ICT) + `trading-daily-track-close.timer`
  (next 16:04 ICT) enabled via `systemctl --user enable --now`;
  pre-merge guard verified (`track --help` rc=2 on exec checkout ->
  skip branch exit 0).

## How to verify

- `systemctl --user list-timers 'trading-daily-track-*'` on tony-dell.
- `tail ~/set-eval/shadow-alerts/journal.jsonl | grep '"kind": "track"'`
  (or journal_id `daily-loop:track:2026-12-18:close`).
- Wiki: Reports:Trading-Strategy-Evaluation-Program/Journal ->
  "Intraday tracking" section.
- `python3 scripts/render-jobs.py --check` in repo.

## Caveats / followups

- First scheduled post-merge fire writes from the exec checkout once
  chaba-repo-sync lands the merge; pre-merge fires skip rc=0 by design.
- marks.jsonl rows only exist for tracked positions — with zero open
  positions the live marks path awaits the next open entry/bridge.
- `regime_as_of` in the track output stays the EOD date (top-level
  label); the overlaid set/mai sub-fields carry `as_of=<today>` +
  `close_source=set_intraday_1h` — cosmetic, same convention as
  reconcile.

lessons:
- condition_path can't gate on a *mode* — when extending an existing script, guard the exec on `<tool> <newmode> --help` rc instead, or pre-merge timer fires rc=2 daily.
- `load_mai` dropna's ~226 warmup rows; any recompute over `mai["px"]` (e.g. regime_postclose SMA200) silently yields NaN on <~430-row fixtures — size synthetic panels accordingly.
- `_fold_journal` status is authoritative, not raw journal status — raw 'open' entry records can be superseded by later exit records (neglect-liquidity basket all closed 2026-12-14 strategy-retired; live open-position count was 0, not 12).
- shadow_alerts resolves LIVE as `<script-dir>/../gold-thb-usd-causality/live` — scratch copies on tony-dell need a sibling symlink to the real gold-thb dir or tg_send/fetch helpers won't resolve.
- marks.jsonl is an append-only observation timeseries — dedupe verbatim rows (same mark_ts) but let newer bars append; don't dedupe by (sid,ticker) alone.
