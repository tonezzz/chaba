# Dispatch outcome — vi-paper off-cycle monitor (weekly mark, alert-only)

Card: `vi-paper-off-cycle-monitor-weekly-mark-a-da33ab` (OPS-2305)
Branch: `dispatch/20261213-150329-close-the-quarterly-cadence-is` — commit `aaaf5f88155`

## What changed

- **`scripts/vi-paper-monitor.py`** (new) — weekly mark-to-market watch
  for the vi-paper ledger. Loads `vi-paper.py` + `vi-backtest.py` via
  importlib (the `vi-flags-backtest.py` pattern) and runs the same mark
  path as `vi-paper.py status`: `fetch_bars_map(refresh=True)` →
  `mark_positions` → `bench_value` against
  `docs/reports/vi-paper-ledger.json`. No scoring, no trades, no ledger
  writes. Alert-only via one deduped board-api `/inbox` entry
  (priority `high`, tags `vi-paper/monitor/anomaly`); state lives at
  `~/var/chaba/vi-paper-monitor-state.json` (`VI_PAPER_MONITOR_STATE`
  override). Anomaly classes per spec: holding ≤-15% since entry,
  holding ≤-10% since last weekly mark, stale marks, |excess vs bench|
  >10pp since last refresh, kill-state change. Dedup: re-alert only on
  signature change or >28d; signature clears on clean weeks so a
  resolved-then-recurring anomaly re-alerts.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new job
  `vi-paper-monitor`: tony_dell, `dispatch: systemd`,
  `on_calendar: 'Sun *-*-* 06:00:00 Asia/Bangkok'`, `persistent: true`,
  `timeout: 15m`, `emit_run: true` (silent weeks still write the
  job-runs envelope), `condition_path` on the script so the unit skips
  cleanly until the merge lands it on the exec checkout.
- **`systemd/generated/tony_dell/vi-paper-monitor.{service,timer}`** —
  rendered units, committed.
- **`docs/ssot/jobs/trading/2026-12-13-vi-paper-monitor.yml`** — runbook
  (decision, behavior, alerts, host/timing rationale, verification,
  caveats).

## Result / verification

- `render-jobs.py --check`: OK, 476 jobs. Units rendered; installed on
  tony_dell via the remote pattern (shipped render-jobs.py +
  ssot.jobs.yml to /tmp, `--host tony_dell --ids vi-paper-monitor
  --install`). Installed units verified **byte-identical** to the
  committed generated files; `list-timers` shows next elapse
  **Sun 2026-12-20 06:00:54 +07**.
- Dry-run on idc02 against the committed ledger: 79 symbols fetched,
  port 998,498 THB (+0.00% since the 2026-12-13 baseline), bench
  +0.00%, kill=alive, **anomalies=0** — correct silent-baseline
  behavior.
- Real run on tony_dell (script staged under `~/`, ledger via
  `VI_PAPER_LEDGER`): same clean result; **state pre-seeded** at
  `~/var/chaba/vi-paper-monitor-state.json` so Sunday's first scheduled
  run already has a weekly-mark baseline.
- `collect_anomalies` unit-checked for all four alert classes — each
  fires with expected text.
- `/inbox` endpoint probed: reachable, validates priority
  (high/medium/low — `high` used).

## How to verify later

- `systemctl --user list-timers vi-paper-monitor.timer` on tony-dell.
- `journalctl --user -u vi-paper-monitor.service` after a Sunday run;
  job-runs envelope in MDDB `job-runs` / `~/var/chaba/reports/
  job-runs.jsonl` (emit_run).
- State: `~/var/chaba/vi-paper-monitor-state.json` on tony-dell.
- First live exercise: the Feb-15-2027 quarterly refresh is the first
  real quarter the monitor watches.

## Notes / discoveries

- **Latent bug found (not fixed, out of scope):**
  `scripts/devnest/sync-opencode-models.py` `file_alert()` posts
  `"priority": "normal"` to board-api `/inbox`, but `do_inbox` only
  accepts `{high, medium, low}` — verified live (`priority must be one
  of ['high','low','medium']`). Its `--alert` inbox entries have likely
  been 400ing whenever breaking drift exists. Worth a small card.
- tony_dell `/tmp` is a 7.5G tmpfs at 80% and returns EDQUOT on writes —
  scratch verification must run from `$HOME`, not `/tmp` (bar-cache
  writes under a `/tmp`-rooted script path fail → mass stale marks).
  Production path (`~/CascadeProjects/chaba/data`) is unaffected (59G
  free on /).
- `condition_path` meant the installed timer is armed but inert until
  merge-sweep lands this branch and chaba-repo-sync pulls it — by
  design; no failed-run noise in the gap.

lessons:
- render-jobs --install is local-only even for the manifest's own host — remote install = ship scripts/render-jobs.py + ssot.jobs.yml to /tmp preserving repo layout, then --host <key> --ids <csv> --install over ssh (re-confirmed).
- condition_path on the script path is the clean guard for jobs whose ExecStart lands via a not-yet-merged dispatch branch — unit skips, no failure, no emit.
- board-api /inbox priority enum is {high,medium,low} — "normal" is rejected; sync-opencode-models.py --alert appears to be silently 400ing (latent bug, flagged on card).
- tony_dell /tmp is a small tmpfs that EDQUOTs — never root scratch verification there; DATA_DIR-relative caches must live under $HOME.
- Pre-seeding ~/var/chaba/<job>-state.json from a manual dry-run-adjacent real run gives the first scheduled run a baseline for delta checks.
