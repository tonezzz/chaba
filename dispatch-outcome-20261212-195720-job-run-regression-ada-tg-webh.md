# Dispatch outcome — jobrun-regress-ada-tg-webhook-watch-tony-omen

## Root cause

`ada-tg-webhook-watch` had 1000+ consecutive rc=1 runs on tony_omen. Verified
live via ssh: every 5m tick failed with
`board_notify: POST http://127.0.0.1:8911/send failed: Connection refused`.

The job's notify path (`board_notify` channel `tg`) targets the ada-tg-relay
`/send` listener, which binds **127.0.0.1:8911 on idc03 only** — a deliberate
loopback contract with no remote path. Commit `496c4d31f4e` (2026-12-08,
OPS-2068 idc03 load rebalance) moved the job idc03→tony_omen without checking
that dependency, so alert delivery was impossible from day one. Whenever the
watcher sees a webhook issue it must notify; delivery failure → exit 1 → the
rc-streak job-run-distill flagged.

Aggravating factor: stale merge `60ab5bf590fa` (dispatch/iphone-immich,
merged 2026-12-08 14:34) resurrected the pre-rebalance `host: idc03` entries
in `ssot.jobs.yml`, so the manifest carried **both** entries per job id. The
idc03 units were still installed and healthy the entire time — I verified
`telegram-webhook-watch: healthy`, `ExecMainStatus=0` on idc03 at 20:01 +07.

## Fix applied

- `docs/ssot/infrastructure/ssot.jobs.yml`: deleted the two
  `host: tony_omen` entries — `ada-tg-webhook-watch` **and**
  `devin-dispatch-tg-watch` (identical defect: same loopback relay dep plus
  it reads the dispatch ledger from the idc03 MDDB leader, also
  connection-refused from tony_omen; it exits 0 so it had been failing
  *silently* since 2026-12-08 — dispatch TG notifications were dead).
  The resurrected `host: idc03` entries remain as sole declarations.
- Deleted stale `systemd/generated/tony_omen/{ada-tg-webhook-watch,
  devin-dispatch-tg-watch}.{service,timer}` (renderer doesn't prune).
- **tony_omen (live):** `systemctl --user disable --now` both timers,
  removed unit files, `daemon-reload`, `reset-failed` — streak source gone.
- **idc03 (live):** no change needed — units already installed/enabled;
  `ada-tg-webhook-watch.timer` re-armed (next elapse verified) and the
  service runs green.

## Verification

- idc03 `ada-tg-webhook-watch.service`: manual start → "healthy", rc=0
  (20:01 +07); timer active (waiting), next trigger scheduled.
- idc03 `devin-dispatch-tg-watch.timer`: enabled, ran 20:02 +07.
- tony_omen: `list-timers`/`list-units` show no trace of either unit.
- `pytest tests/ops/test_render_jobs.py`: 43 pass; the single
  GeneratedTree failure is the known pre-existing manifest/generated drift
  (tony_dell set-paper-trade/set-stock-screen, fleet-restic-backup on
  idc02/idc03) — unrelated files, fails on clean HEAD per KNOWN_PITFALLS.
  I reverted the unrelated fleet-restic-backup re-render to keep the diff
  scoped.

## Wider issue found (not fixed here — out of scope)

The OPS-2068 rebalance likely broke every moved job that uses
`board_notify` tg or idc03-local MDDB. Confirmed on tony-dell:
`hotmail-mail-watch` logs `POST 127.0.0.1:8911/send failed` every tick
(silent — exits 0), and `news-flood` is rc=1 failing on MDDB
connection-refused. Expect job-run-distill cards for the rc-failing ones;
the exit-0 silent ones need a sweep. Documented in
`docs/ssot/jobs/ops/2026-12-12-ops2068-rebalance-loopback-deps.yml`.

## How to verify

- `ssh tony-omen 'systemctl --user list-timers | grep -E "ada-tg-webhook|devin-dispatch-tg"'` → empty.
- `ssh idc03 'journalctl --user -u ada-tg-webhook-watch.service -n 5'` → healthy, rc=0.
- After merge + repo-sync: `python3 scripts/ops/job-runs.py list --job
  ada-tg-webhook-watch --host tony_omen --since 1d` → no new envelopes;
  the auto-card closes when the streak stops.

lessons:
- board_notify channel=tg is loopback-only to idc03's ada-tg-relay (:8911); never move a tg-notifying job off idc03 without a remote send path.
- OPS-2068-style host rebalances must grep job exec/env for loopback deps (board_notify tg, idc03 MDDB, served-checkout cwd) before moving units.
- Stale dispatch-branch merges can resurrect deleted/changed ssot.jobs.yml entries as per-host duplicates — diff job ids across hosts after big merges.
- render-jobs.py never deletes stale generated/<host>/ files; remove them by hand when a job leaves a host.
- Jobs that exit 0 on notify failure (devin-dispatch-tg-watch) fail silently — rc-streak distill only catches nonzero exits.
