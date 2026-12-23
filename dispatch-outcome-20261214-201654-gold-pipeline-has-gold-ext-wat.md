# Dispatch outcome — kasset-timer-watchdog (attempt 2)

## What changed

New sibling watchdog `kasset-ext-watchdog` on idc03 (every 30m), modeled on
`gold_ext_watchdog.py`. Prior attempt (kk_mac_local/qwen3:8b) produced zero
commits; this run implemented the full deliverable.

- `experiments/kasset-fund-recon/live/kasset_ext_watchdog.py` — stdlib-only;
  one ssh round-trip to tony-dell stats/cats producer signals, alerts Tony's
  Ada DM via ada-tg-relay :8911 once per incident-set, re-arms on recovery.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `+kasset-ext-watchdog`
  (host idc03, every 30m, emit_run).
- `systemd/generated/idc03/kasset-ext-watchdog.{service,timer}` + regenerated
  `docs/ssot/generated/jobs.{idc03,tony_dell}.yml` (tony_dell hunk is
  pre-existing manifest/catalog drift the renderer fixed).
- `docs/ssot/jobs/infrastructure/2026-12-14-kasset-ext-watchdog.yml` — trail.

## Signals checked (vs spec cadences)

- FAST 100min: `kasset_summary.json` mtime (recon rewrites every
  kasset-my-page run), `my_funds.log`, `my_portfolio.log`,
  `ylg_email_sync.log` mtimes.
- DAILY 26h: `cash_summary.json` + `cash_positions.log` (06:45 harvest).
- WEEKLY 8d: newest `~/bank-harvest/kasset-search/kasset_*.json` — the
  `--search` caches refresh every Sun 05:30 run even with no new mail.
- STATE 120h: `my_funds_state.json`/`my_portfolio_state.json` `.at` —
  sha1-gated, proves a successful board-api /lesson post, not just a
  fired timer.
- Gold-eval window set (`gold_tg_report_state`/`watch_state`/
  `my_gold_state`, 75min, YLG window + Mon<09:00 grace) re-checked as
  mutual dead-man.

Key design correction vs naive spec reading: the `*_state.json` files are
change-gated heartbeats-of-content, not run heartbeats — freshness on them
uses a 120h threshold; run liveness comes from log/summary mtimes.
`kasset_trades.jsonl` and `kasset-harvest.log` were rejected as weekly
signals (merge-gated writes; shared with daily nav-harvest appends).

## Verification

- `py_compile` clean; `render-jobs.py --check`: OK 498 jobs, 8 hosts.
- Live dry run from this host: ssh tony-dell reachable, all 13 signals
  fresh → `ICT ok gold=active`, rc=0, no alert sent.
- Simulated-stale run: alert fired once with full signature listing all
  stale signals (verified send path up to the DM call).

## Not done / residual

Unit is committed but NOT installed on idc03 (dispatch can't deploy).
Post-merge + repo-sync: `render-jobs.py --host idc03 --ids
kasset-ext-watchdog --install` (or jobs-units-converge). Card
`auto_done_when` is absent — kanban-act will hold in review until
`service_active:kasset-ext-watchdog.timer@idc03` evidence exists.

lessons:
- `my_funds_state.json`/`my_portfolio_state.json`-style sha1-gated state files are content-change markers, not heartbeats — never freshness-check them at job-cadence thresholds.
- `kasset_trades.jsonl` is merge-gated (empty runs abort rather than overwrite) — use the `kasset-search/` cache dir mtimes as the weekly-harvest heartbeat instead.
- `kasset-harvest.log` is appended by BOTH kasset-trade-harvest (weekly) and kasset-nav-harvest (daily) — shared log files can't mark a specific job's cadence.
- Prior attempt ran on kk_mac_local/qwen3:8b and produced no commits — card needed a real devin lane; comms showed "session produced no commits" before this run.
