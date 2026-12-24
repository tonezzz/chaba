# Dispatch outcome — mddb-backup-service-starved-by-90min-cap-2dea1d (attempt 3)

## What this session did

Recovered and completed the work of two prior dispatch attempts that were
killed by the stagnation gate mid-verification (attempts 1+2 on tony-dell /
tony-macbook; attempt-2's branch `3df181181a2` was unreachable — tony-macbook
offline — so its collector fix was re-implemented here).

Two commits on `dispatch/25691209-183021-evidence-verified-2026-12-08-2`:

1. `1733911d756` — ssot.jobs.yml mddb-backup (idc03) `timeout: 90m -> 4h` +
   `env MDDB_BACKUP_NATIVE_WAIT_S=3600`; regenerated
   `systemd/generated/idc03/mddb-backup.service`; `timer-sentinel.py`
   `_heal_reason` now requires `state.exit` (ExecMainStatus) == "0" in
   addition to `exit_mono > 0` (fixes the 12-08 false auto-resolve of
   timer-alert-idc03-mddb-backup); trail doc.
2. `e3575ffe69d` — backup-running guard fix in `ops-daily-restart.sh`,
   `restart-with-health.sh`, `mddb-ops-maintenance.yml` (`is-active` exits
   non-zero on "activating" = the whole run for a oneshot, so guards never
   fired — ops-daily-restart SIGTERM'd mddb-ops mid-pull 04:31 on 12-09);
   **`timer-timeline-update.py` now persists ExecMainStatus as `exit` into
   state.json** (without this the sentinel heal gate would have stayed
   disabled fleet-wide — attempt-2's catch); `test_timer_sentinel_heal.py`
   extended to 10 cases covering heal / SIGTERM-flip / exit-code /
   missing-field / dash-field — all pass; trail doc completed.

## Verified live state (idc03, checked ~18:40 +07)

- `mddb-backup.service`: `TimeoutStartUSec=4h`,
  `Environment=MDDB_BACKUP_NATIVE_WAIT_S=3600` — the rendered unit from
  attempt-1 is live.
- Guard scripts already hot-patched on idc03 by attempt-2:
  `~/.local/bin/mddb-restart-with-health.sh` (mddb-restart.service drop-in
  target) and exec-checkout `scripts/mddb/{ops-daily-restart,restart-with-health}.sh`
  (dirty in `~/CascadeProjects/chaba`, preserved by git-safe-pull autostash
  until merge makes them canonical). Tomorrow's 04:32
  mddb-ops-daily-restart is therefore guarded even if merge lags.
- `~/mddb-backups/`: `mddb-ops-20261209-0734.db.gz` (4.3G) + leader 6.9G +
  cms 789M all landed; the 07:34 service run finished 10:18 with
  `Result=success, ExecMainStatus=0` — **consecutive-run evidence #1**.
  Attempt-2's makeup unit also landed `mddb-ops-20261209-0532.db.gz` (4.1G).
- `render-jobs.py --host idc03 --check` → OK 461 jobs (generated unit in
  sync with ssot.jobs.yml).

## In-flight verification

- Fired `systemctl --user start mddb-backup.service` on idc03 at 18:38:34
  (manual run under the live 4h unit — run #2 candidate, ETA ~21:15-21:45).
  Verify: `journalctl --user -u mddb-backup.service --since "18:38"` on
  idc03 for "backup ok (native, server-verified)" x3 + "backup run complete"
  and `systemctl --user show mddb-backup.service -p Result,ExecMainStatus`.
- Strict done-condition (>=2 consecutive *nightly* runs): tonight
  2026-12-10 02:30 +07 and 2026-12-11 02:30 +07 — post-merge observation,
  cannot complete in-session. The 07:34 run + tonight's manual run +
  tonight's nightly would be three consecutive exit-0 sweeps if all pass.
- Deploy path after merge: idc03 exec-checkout sync (15-min cadence) picks
  up guard scripts; tony-omen repo-sync picks up timer-sentinel.py +
  timer-timeline-update.py (heal stays conservatively off until the
  collector's next tick writes `exit`).

## Risks / notes

- ops DB still ~23G growing ~5-8G/day (root cause tracked in
  mddb-ops-52gb-ops-db-bloat / compaction-cadence cards) — 4h cap is
  headroom, not a fix; per-bank split remains the fallback.
- filecopy fallback cannot verify a live bbolt cat (invalid freelist x3
  on 12-09) — native /v1/backup path is the only reliable leg; NATIVE_WAIT_S
  3600 covers ~25min staging at current sizes.
- `mddb-ops-20261209-0233.db.gz.UNVERIFIED` (4.1G) left in ~/mddb-backups —
  corrupt artifact from the killed run; retention/offload will age it out.
- Disk: 62G free after offload; guard needs ~44G for ops — marginal but OK.

lessons:
- `systemctl --user start` on a oneshot BLOCKS until completion — fire-and-check via a second ssh or `systemd-run`; do not hold the session on it.
- Dispatch branches from killed attempts may exist only on the originating host's local repo — check `git branch` locally AND ssh the other runner host before assuming work is lost.
- Sentinel heal gates that read collector state must verify the collector actually persists every field they check — a missing key silently disables the feature, not just the check.
- `is-active` exits non-zero on "activating" — for Type=oneshot that is the entire run; any "skip while X runs" guard must match state text, not exit code.
- Custom merge drivers (merge-jobs-yaml) can leave a file staged-but-conflicted with no markers — inspect `git diff --cc` and hand-apply when `git cherry-pick --continue` refuses on staged changes.
