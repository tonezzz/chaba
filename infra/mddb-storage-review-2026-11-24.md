# Review — idc03 MDDB storage findings (2026-11-24)

Follow-up on the two flags in `mddb-storage-benchmark-2026-11-24.md`.
Read-only investigation; nothing was changed on any host. Both findings are
real, and the backup one is an active incident already being handled.

## Finding 1 — mddb-ops DB at 69.88 GiB

**Verdict: real and getting worse; needs a maintenance window.**

Evidence:

- Live file is 75,030,077,440 bytes (69.88 GiB). Both `/v1/stats` and
  `/v1/vector-stats` answer `statsPending: true` — the KB notes these are
  unanswerable on big/loaded DBs, so this is itself a size symptom.
- **Retention has silently stopped on the largest collection.** Today's
  09:30 prune run logged `host-logs: list failed — timed out` against the
  leader (:11026), while all the HA collections pruned normally. The
  11-23 run logged the same timeout. So host-logs has not been pruned for
  at least two cycles, and bloat → timeouts → more bloat.
- `prune-old-docs.timer` is enabled and the service exits 0 — the timeout
  is swallowed, so no alarm fires. Any monitor that only checks exit
  status will report this as healthy.
- Card `docs/ssot/kanban/cards/idc03-disk-cleanup-20261124.yml` (Tier 2)
  already identifies the likely shape: mostly bbolt freelist from pruned
  host-logs; fix is `prune-old-docs.py --dry-run` then offline bbolt
  compact (Procedure C, `.pre-compact` rollback), with downtime and Tony's
  approval.

The 50 GiB threshold in my benchmark was a review heuristic, not an SSOT
bar. The actionable signal is the prune timeout and the backup failures
below, not the number alone.

## Finding 2 — mddb-cms backup gap

**Verdict: worse than "1 generation" — zero valid CMS backups on host.**
This is an active incident; partial remediation is done, two actions open.

What actually happened on 11-24:

1. 02:30 `mddb-ops` native `/v1/backup` produced no file.
2. Filecopy fallback streamed the 69.9 GiB live DB uncompressed → ENOSPC,
   then 3 open-verify attempts failed (`invalid freelist page`, `page
   13234668 already freed`) → a 70 GiB `.UNVERIFIED` file was left behind.
3. `mddb-cms` native dump staged fine in-container (11.7 GiB), but the
   `podman cp` to host produced only **884,408,320 bytes** — 7% of the
   12.62 GiB live DB. It has a valid bbolt magic header but is truncated,
   so it is **not a restore point**. The script then deleted the good
   in-container staging (`rm -f /app/backups/*`).
4. `gzip` hit `No space left on device` at 04:28, yet the script logged
   `backup ok (native)` and only the systemd unit failed.

**Root cause: the hardened script was never deployed.** The live
`~/mddb-backup.sh` is 92 lines and hashes `ee308c6c…`; the repo copy
`stacks/idc03/mddb/mddb-backup.sh` is `bea20128…`. The live one has no
pre-flight headroom check, no `.tmp`+`gzip -t` integrity gate, no retention
cap, and uses `set -uo pipefail` (no `-e`, hence the false "backup ok").
The SSOT job doc `2026-11-19-backup-disk-headroom-guard.yml` still says
`deploy to idc03 pending merge` — that step never happened.

Recovery state (from card comms + live check):

- 09:01 Tony approved deleting both invalid UNVERIFIED filecopies
  (57G + 70G). Current disk: 233G used / 58G free (81%). Good copies
  (`mddb-20261123/24-0230.db.gz`) pass `gzip -t`; no debris remains.
- An ops off-host snapshot exists at **idc02:
  `~/mddb-backups/ops-offhost-20261124.db.gz`** (12 GB). Devin's 12:54
  card update records full verification: `gzip -t` OK, decompressed to
  70G, opened with a throwaway mddbd (healthy in 18s) and returned the
  same document as live; raw 70G temp copies were removed. This is a
  valid restore point, now held in two places (see below).

## Storage outcome (2026-11-24 14:16)

The verified ops snapshot now has two copies:

- idc02 `~/mddb-backups/ops-offhost-20261124.db.gz` (12 GB, mode 600)
- tony-dell restic snapshot `0a2cd4d8` in
  `/dell-backup/restic-fleet/idc02`, tag `mddb-ops-20261124`
  (11.832 GiB processed, 4.177 GiB stored)

Re-verified 2026-11-26 (both restore points intact):

```bash
ssh idc02 'ls -l ~/mddb-backups/ops-offhost-20261124.db.gz'
# -rw------- ... 12704353544 ... ops-offhost-20261124.db.gz

# The restic repo password lives only in ~/.config/secrets/restic-fleet.env
# on the operator host; feed it over stdin so it never lands in an argv.
set -a; . ~/.config/secrets/restic-fleet.env; set +a
ssh tony-dell 'RESTIC_PASSWORD_FILE=/dev/stdin restic -r \
  /dell-backup/restic-fleet/idc02 snapshots \
  --tag mddb-ops-20261124 --json' <<< "$RESTIC_PASSWORD"
# short_id 0a2cd4d8, path /home/tony/mddb-backups/ops-offhost-20261124.db.gz
```

## Remediation progress (2026-11-24)

1. **Hardened backup script — DONE 14:24.** Repo copy deployed to
   `idc03:~/mddb-backup.sh` (hash `bea20128…`, matches `origin/master`),
   syntax-checked, old 92-line script kept as
   `~/mddb-backup.sh.pre-hardened-20261124`. The systemd unit already
   points at that path, so the 02:30 timer picks it up automatically.
   With ~121G free and a 69.9G ops DB, the new 2x pre-flight will skip
   `mddb-ops` tonight (expected and safe) until the compact frees space.
2. **Fresh mddb-cms backup — DONE 14:32.** `idc03:~/mddb-backups/mddb-cms-20261124-1424.db.gz`
   (2.7G, mode 600), produced by the deployed script with
   `MDDB_BACKUP_INSTANCES="mddb-cms:11027"`. Log: `backup ok (native,
   server-verified)`; independent `gzip -t` passed (`GZIP_OK`). This
   replaces last night's truncated fragment.

   Tidy-up: the stale `mddb-cms-20261124-0426.db` (844M, known-truncated)
   was deleted after the new copy was confirmed present and mode 600.
   `umask 077` was added to the repo script and deployed (hash
   `4b45a714…`), so future artifacts are 600 by default; the previous
   deployed copy is kept as `~/mddb-backup.sh.pre-umask-20261124`.
3. **mddb-ops offline compact — scheduled Sun 2026-11-29 05:00 +07.**
   See the runbook below; it needs DB downtime, so it was not executed now.
4. **Prune failures now surface.** `prune-old-docs.py` swallowed list and
   delete-batch failures and always exited 0. It now returns non-zero;
   a dry-run reproduced `host-logs: list failed — timed out` with
   `EXIT=1`. Deployed to idc03 (hash `77688ee8…`), previous copy kept as
   `.pre-alert-20261124`. Caveat: idc03 already has many failed user units
   and the prune service has no `OnFailure` handler, so this is
   failure-visible, not a board alert — a dedicated alert still needs a
   target decision. The host-logs timeout itself is a real, recurring
   retention failure.

   **Decision 2026-11-24: keep host-logs, do NOT drop/re-ship.** Diagnosis:
   589,482 docs and 17s for a single `/v1/search` result mean enumeration is
   past the paging wall; a re-ship would need cursor resets on 8 hosts plus
   hundreds of 500-doc shipper runs, leaving log search empty meanwhile.
   Devin's 2026-11-11 card `prune-old-docs-sweep-exits-in-223ms` records the
   proven fix — a compact+filter rebuild restored enumeration at 142k docs
   and the sweep then deleted ~17k stale docs. So the scheduled compact is
   the first move; step 7 of the task now runs a read-only prune dry-run
   immediately after it to see whether enumeration has recovered. No
   collection drop and no cursor changes.

   Both code edits are committed as `385b064828`
   (`fix(log-pipeline): surface MDDB add failures`) on
   `fix/log-add-failure-signals`, pushed and merged to `origin/master`,
   and are now present in idc03's `chaba-kanban-sync` worktree via its
   normal fetch + `git reset --hard origin/master` cycle.

## mddb-ops compact runbook (Procedure C — vector-safe)

Preconditions: verified restore point (done — two copies above; the exact
re-verification commands, including the restic password-via-stdin method,
are in the "Storage outcome" section), low-load window, Tony's go-ahead
for downtime.

Space check (2026-11-24): DB is 75.5 GiB / 19.79M pages; the on-disk
freelist encodes ~16.8M free pages (~85%), so live data is roughly 11–15 GiB
and the compact output should fit easily in the 129 GiB free. `bbolt compact`
still needs source + output on the same filesystem simultaneously, so abort
if free space drops below 60 GiB at the start. The KB claim that
`golang:1.23-bookworm` was pre-pulled was false; pulled it 2026-11-24 and
baked `localhost/bbolt-compact:1.4.3` so the run needs no network.

Scheduled: Sun 2026-11-29 05:00 +07 (same slot as `mddb-restart.timer`,
confirmed via `systemctl --user list-timers`) as one-shot OpenChamber task
`8e5df1ef-6a48-4a43-a8ee-cee08bffe45a` — "mddb-ops offline compact". The
task aborts without stopping anything if either restore point, free space
(<60 GiB) or pre-flight health fails, and always keeps the rollback file
on error.

```bash
# 0. optional but recommended: read-only size / prune estimate
ssh idc03 'python3 ~/CascadeProjects/chaba/scripts/ada/prune-old-docs.py --dry-run --only host-logs'
ssh idc03 'df -h / | tail -1'   # abort if < 60G free

# 1. stop the leader
ssh idc03 'systemctl --user stop mddb-ops.service'

# 2. compact in place (prebuilt image, no network needed at run time)
ssh idc03 'podman run --rm -v ~/.config/containers/mddb-ops/data:/work:U \
  localhost/bbolt-compact:1.4.3 \
  /go/bin/bbolt compact -o /work/mddb-compact.db /work/mddb.db'

# 3. swap, keeping the rollback file
ssh idc03 'podman unshare sh -c "cd ~/.config/containers/mddb-ops/data && \
  mv mddb.db mddb.db.pre-compact && mv mddb-compact.db mddb.db"'

# 4. restart and verify health + doc counts + a vector search before cleanup
ssh idc03 'systemctl --user start mddb-ops.service'
ssh idc03 'curl -sf http://100.102.134.91:11026/v1/health'
# then only after verification:
ssh idc03 'podman unshare rm ~/.config/containers/mddb-ops/data/mddb.db.pre-compact'
```

Expect the read/write pass over 75.5 GiB to take considerably longer than
the KB's 10–15 min note for an 8.8G DB; downtime is the whole sequence
(compact + swap + health/vector verification). Rollback is the
`.pre-compact` file, retained until verification passes. Also fix the
swallowed `host-logs: list failed — timed out` in the prune timer so
retention failures alert.
