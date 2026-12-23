# Dispatch outcome — mddb-cms-wedge-healthcheck

Card: `mddb-cms-wedge-healthcheck` (docs/ssot/kanban/cards/mddb-cms-wedge-healthcheck.yml)
Branch: `dispatch/25691214-093414-incident-mddb-cms-service-acti` — commit `185e8074c50`
Trail doc: `docs/ssot/jobs/mddb/2026-12-14-cms-wedge-watchdog.yml`

## What changed

- **`scripts/mddb/cms-wedge-watchdog.py`** (new) — modeled on
  `scripts/litellm/liveliness-watchdog.py` (probe → consecutive-failure
  state → deduped board-api alert card) plus the auto-restart semantics
  of the temporary `litellm-liveliness-guard.sh` pattern. Unlike the
  litellm watchdog it DOES restart — this card's done-when requires
  auto-recovery.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — new job
  `mddb-cms-wedge-watchdog` (host idc03, systemd, every 2min, timeout
  8m, emit_run, `BOARD_API=http://127.0.0.1:8787`).
- **`systemd/generated/idc03/mddb-cms-wedge-watchdog.{service,timer}`**
  — rendered via `scripts/render-jobs.py --host idc03 --ids
  mddb-cms-wedge-watchdog`.

## Behavior contract

- Probes `http://100.102.134.91:11027/health` (curl --max-time 8s) every
  2min. 2 consecutive failures (~4min) → auto-creates/reopens board-api
  card `mddb-cms-wedge-alert` + WEDGE SUSPECTED comment. 3 consecutive
  failures (~6min) → `systemctl --user restart mddb-cms.service`, then
  polls /health up to 120s and comments POST-RESTART OK / STILL FAILING.
  Recovery → RECOVERED comment. Exits 1 on probe failure so
  job-emit/fleet-health sees the wedge too.
- Restart gates: skip while `mddb-backup.service` is
  active/activating/reloading (same is-active text-match guard as
  `restart-with-health.sh`/`ops-daily-restart.sh`); skip while
  mddb-cms.service is activating/reloading; 20min cooldown; 6
  restarts/day cap.

## Verification (done-when evidence)

- **Install**: converge playbook ran from this worktree
  (`ansible-run.sh playbooks/jobs-units-converge.yml --limit idc03
  -e jobs_units_apply=true`) — units copied; one transient D-Bus
  daemon-reload timeout, finished with manual `enable --now`. Timer
  `mddb-cms-wedge-watchdog.timer` is enabled+active; natural 2-min runs
  rc=0 (`probe ok http=200`, job-emit `service_result=success`).
- **Simulated wedge**: timer stopped, script run on idc03 with
  `MDDB_CMS_HEALTH_URL` → dead port + isolated state file. fails 1→2
  alerted (card auto-created), fails=3 fired the real
  `systemctl --user restart mddb-cms.service` (ActiveEnterTimestamp
  09:46:36), episode closed RECOVERED when the real URL went 200.
  Alert card comms show the full WEDGE→AUTO-RESTART→RECOVERED sequence.
- **(b) daily-restart parity**: considered and deferred — documented in
  the job note (weekly `mddb-restart` already covers all four banks;
  first observed cms wedge; daily restart = guaranteed ~1-3min cms
  outage). Revisit if the watchdog fires repeatedly.
- **(c) backup failure**: VERIFIED caused by the wedge — journal shows
  leader leg ok 02:43, ops leg ok 03:09, then the mddb-cms leg ran
  03:09→06:30:14 until the 4h TimeoutStartSec SIGTERM. Healthy baseline
  (Dec 13) cms leg was ~14min. Wedge onset ~03:0x, ~6h before the manual
  restart. Tonight's 02:30 `mddb-backup.timer` is the end-to-end
  confirmation; no rerun needed.

## Notes / side effects

- The converge run also corrected pre-existing drift on idc03:
  `embed-pool-capacity-kk-mac.service`/`.timer` bytes now match the
  committed manifest (idempotent converge doing its job).
- The script was scp-installed into idc03's exec checkout
  (`~/CascadeProjects/chaba`) ahead of merge so the timer is functional
  now; content is identical to the committed file — repo-sync converges
  post-merge.
- Drill finding worth keeping: mddb-cms `/health` returns **503**
  through the post-restart bbolt replay + vector rebuild (~60-110s) and
  only then 200; systemd READY fires before /health is green. The
  watchdog treats non-200 as failure (correct) and the cooldown prevents
  restart loops during the rebuild window.

## How to verify

- `ssh idc03 'systemctl --user list-timers mddb-cms-wedge-watchdog.timer'`
- `ssh idc03 'journalctl --user -u mddb-cms-wedge-watchdog.service -n 20'`
- Board card `mddb-cms-wedge-alert` holds the drill episode comms.
- `python3 scripts/render-jobs.py --check` validates the manifest;
  `python3 -m py_compile scripts/mddb/cms-wedge-watchdog.py`.

lessons:
- mddb-cms /health returns 503 (not connection-refused) during the ~60-110s post-restart bbolt+vector rebuild — systemd READY precedes health-green; any health-gated restart logic must tolerate this window (cooldown does).
- jobs-units-converge copies the whole host manifest — safe to run from a dispatch worktree only after confirming `git diff HEAD origin/master -- systemd/generated/<host>/` is empty; a transient D-Bus daemon-reload timeout is recoverable with a manual `systemctl --user daemon-reload && enable --now <timer>`.
- A "simulated wedge" for accept-queue-class bugs doesn't need iptables/root: point the probe env override at a dead port with an isolated state file — the script can't distinguish unreachable from wedged, and the restart path is identical.
- The 4h mddb-backup TimeoutStartSec means a wedged late-sweep instance burns the whole window — backup journal per-instance "backup ok" lines are the fastest wedge-onset forensics (compare leg durations vs the previous night's baseline).
