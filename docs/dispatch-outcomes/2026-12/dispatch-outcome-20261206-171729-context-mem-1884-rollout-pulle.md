# Dispatch outcome — mddb pre-upgrade backup retention prune (MEM-1917)

Card: `mddb-pre-upgrade-backup-retention-prune-b161dd`
Branch: `dispatch/20261206-171729-context-mem-1884-rollout-pulle` @ `492f396d62e` (not pushed)

## What changed

- **`docs/ssot/infrastructure/ssot.mddb-retention.yml`** — new
  `backup_files.pre_upgrade` section declaring the rule: a
  `*-pre-<version>-*` snapshot in `~/mddb-backups` is deletable only
  when (1) it is NOT the newest pre-upgrade file for its bank in that
  dir, (2) every rollout card matching the version digits is
  `column: done` (archived cards count), and (3) `soak_days: 7` elapsed
  since the later of file mtime and newest matched card `updated`.
  Unresolvable => KEEP. Per-host dir map: idc03 `~/mddb-backups`;
  idc02 `~/mddb-backups` + `~/mddb-backups-idc03`.
- **`scripts/mddb/pre-upgrade-backup-prune.py`** — the enforcer.
  Dry-run default, `--apply` deletes, `--notify` posts `/comment` on
  matched rollout cards. Card lookup reads the local checkout's
  `kanban/cards/**/*.yml` (incl. `archive/`); board-api only when no
  checkout exists. `instance_aliases: {mddb-leader: mddb}` because the
  rollout named the leader snapshot differently from the nightly
  instance name.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — `mddb-pre-upgrade-prune`
  daily timers: idc03 `*-*-* 05:15`, idc02 `*-*-* 05:10` (after each
  host's backup window; file-only, 10m).
- **Rendered artifacts** — `systemd/generated/{idc02,idc03}/
  mddb-pre-upgrade-prune.{service,timer}` + regenerated
  `docs/ssot/generated/jobs.{idc02,idc03,tony_dell,tony_omen}.yml`.
  The render pass also picked up pre-existing manifest drift
  (gmail-mail-archive, recall-ledger-aggregate units; catalog entries
  for deploy-window/embed-upstream-watch/jev-lane-probe etc.) — the
  known jobs-render drift from past pitfalls; generated tree is now
  consistent with the manifest.
- **`tests/mddb/test_pre_upgrade_backup_prune.py`** — 14 unittest cases.
- **`docs/ssot/jobs/mddb/2026-12-06-pre-upgrade-backup-retention.yml`** —
  trail doc with context, policy, verification, expected-first-prune.

## Result

Root cause confirmed live: `*-pre-*` names match neither
`mddb-backup.sh`'s `"$c"-2*` KEEP_COPIES glob nor the offload script's
identical glob — the six 2.19.14 files (~4.3G idc03 + 2.14G idc02) had
no retention path and would sit until the 80G dir cap caught them.

Verified:
- `python3 -m unittest tests.mddb.test_pre_upgrade_backup_prune` — 14/14 OK.
- `render-jobs.py --check` — OK 362 jobs / 8 hosts; generated == render.
- Live dry-run idc03: 3 real files found, all `keep — newest
  pre-upgrade backup for bank` (correct: they ARE the rollback floor).
- Live dry-run idc02: embed file 2.14G found across both declared dirs,
  keep newest-per-bank.
- Live `--apply --soak-days 0` on synthetic files (idc03 /tmp): deleted
  only the non-newest file, kept the newest — delete path proven.
- Soak math verified: eligible timestamp computed as
  `max(file mtime, card updated 2026-12-06 17:04) + 7d = 2026-12-13`.

Expected first auto-prune: **none immediately** — every current
`*-pre-*` file is newest-per-bank and always retained. The 2.19.14 set
is the standing rollback floor until a newer pre-upgrade backup appears
per bank; the older one then becomes eligible after its own
card-close + 7d soak. Install follows the standard lane (merge →
chaba-repo-sync → `render-jobs.py --host <h> --ids
mddb-pre-upgrade-prune --install`).

## How to verify

- `python3 -m unittest tests.mddb.test_pre_upgrade_backup_prune`
- On idc03 after merge+sync:
  `cd ~/CascadeProjects/chaba && python3 scripts/mddb/pre-upgrade-backup-prune.py`
  → expect keep-newest lines for the 3 files.
- `journalctl --user -u mddb-pre-upgrade-prune.service` after first run.

## Follow-ups (not done — flagged on card)

- `*-pre-*` files are also invisible to `mddb-backup-offload` (same
  glob), so they never reach the idc02 archive tier — widen the offload
  glob (host-local script, not in repo) or accept local-only retention.
- Stray `mddb-20261122-0230.db` (658M uncompressed, Nov 22) sits in
  idc03 `~/mddb-backups` outside every glob — nightly-retention debris,
  not pre-upgrade scope.
- con01 follower retains `mddb.db.pre-2.19.14` (7.8G) +
  `mddb.db.pre-reseed2-20261113` (8.3G) in its data dir — different
  surface (container data, not ~/mddb-backups), flagged in the rollout
  report already.

lessons:
- "retention already lives in X" can be a glob that silently excludes
  the new file class — mddb-backup.sh KEEP_COPIES and the offload both
  key on `"$c"-2*`, so `*-pre-*` files were invisible to every layer.
  Check the actual filename patterns before assuming coverage.
- Rollout snapshot names don't follow the nightly instance naming
  (`mddb-leader-pre-*` vs instance `mddb`) — bank grouping needs an
  explicit alias map or it splits one bank into two groups.
- scripts run from /tmp or outside a repo tree crash on eager
  `Path(__file__).parents[N]` defaults — resolve CHABA_REPO lazily.
- unittest discovery hangs ~60s/test if a "no local cards" path falls
  back to board-api — keep the network fallback behind "checkout dir
  absent", not "no match", so tests and scheduled runs stay offline.
