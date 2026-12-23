# Dispatch outcome — disk-auto-idc03-root: mddb-backup retention-tighten

## What was done

Executed Tony's approved retention-tighten lever on idc03:

- Edited canonical `stacks/idc03/mddb/mddb-backup.sh`: `KEEP_COPIES`
  default `:-3` -> `:-2`, `CAP_GB` default `:-80` -> `:-40`.
- Deployed to idc03 via the documented path
  (`scp stacks/idc03/mddb/mddb-backup.sh idc03:~/mddb-backup.sh`);
  md5 `98cec7910f9ae55df98c78507957c281` identical both sides,
  `bash -n` clean.
- Confirmed no competing config: `mddb-backup.service` sets only
  `MDDB_BACKUP_NATIVE_WAIT_S=3600`, no `.service.d` drop-ins, and no
  shell/profile env sets `MDDB_BACKUP_KEEP_COPIES`/`MDDB_BACKUP_CAP_GB`
  — the script defaults are the live config for the 02:30 timer run.
- Wrote trail: `docs/ssot/jobs/mddb/2026-12-12-backup-retention-tighten.yml`.

## Result / done-condition

- Config on idc03 now resolves to KEEP_COPIES=2, CAP_GB=40. PASS.
- `df -h /` on idc03: **79% used, 62G free** — below the 90% critical
  bar. PASS (already recovered before this change: ~/mddb-backups is
  13G / newest-1 per instance, consistent with the offload prune path;
  next scheduled offload run Sun 2026-12-13 10:00 +07).
- Retention is forward-looking: ~/mddb-backups (13G) is already under
  the new 40G cap, so tonight's 02:30 run deletes nothing extra; the
  tighter policy binds on future growth.

## How to verify

```
ssh idc03 'grep -n "KEEP_COPIES=\|CAP_GB=" ~/mddb-backup.sh; df -h /'
# expect :-2 / :-40 and <90%
```

Rollback: revert the two defaults (or set `MDDB_BACKUP_KEEP_COPIES=3`
/ `MDDB_BACKUP_CAP_GB=80` in the unit env) and re-scp.

## Notes for reviewer

- Rollback depth is now 2 nightly copies locally + offload history on
  idc02 + gdrive tiers — the tradeoff Tony accepted in the request
  answer.
- Not addressed (out of scope, flagged in card comms 17:15): the
  mddb-backup.service false-success ledger bug and headroom-skip
  behavior.

lessons:
- idc03 disk pressure can resolve between audit and pickup — always
  re-check `df` and `du` on the target before executing a lever;
  here / was already 79% via the backup-dir prune path.
- mddb-backup retention knobs are script env-defaults
  (`MDDB_BACKUP_*`), not unit config — grep the deployed
  `~/mddb-backup.sh` and `systemctl --user cat` for drop-ins before
  choosing where to change them.
