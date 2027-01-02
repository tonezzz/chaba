# dispatch-outcome — mddb-preupgrade-offsite-copies-no-prune-path

Date: 2027-01-02 · Host: idc03 (dispatch worktree) · Card: mddb-preupgrade-offsite-copies-no-prune-path (MEM-3958)

## Result: already covered — verified live, no code change needed

The card's premise is stale. It claimed offloaded `*-pre-*` snapshots in
`idc02:~/mddb-backups-idc03` "match neither prune glob" because
`mddb-pre-upgrade-prune.py` "runs on idc03 and scans only idc03's local
~/mddb-backups". In fact the same 2026-12-06 change that created the
prune job (commit `492f396d62e`, card
`mddb-pre-upgrade-backup-retention-prune-b161dd`) declared a **second
leg on idc02** — `mddb-pre-upgrade-prune` daily 05:10 in
`docs/ssot/infrastructure/ssot.jobs.yml` — whose
`dirs_by_host.idc02 = ["~/mddb-backups", "~/mddb-backups-idc03"]` in
`docs/ssot/infrastructure/ssot.mddb-retention.yml` has included the
offload dir since day one. That is spec option (b) already deployed,
implemented better than proposed (local scan, no ssh dependency, real
card corpus from the idc02 exec checkout).

## Evidence (all verified live 2027-01-02)

- `systemctl --user list-timers mddb-pre-upgrade-prune.timer` on idc02:
  active; last run 2027-01-02 05:11 +07 rc=0.
- idc02 journal shows the job scanning both declared dirs daily;
  2026-12-31 + 2027-01-01 runs found the three `*-pre-2.19.14*` offsite
  files (~4.3G) and kept each correctly as "newest pre-upgrade backup
  for bank".
- Those files were removed manually in the 2027-01-01 disk cleanup
  (dir mtime 18:45; the 2027-01-02 05:11 run found none). The dir now
  holds only 3 dated hot-tier snapshots (9.4G).
- idc03 `~/mddb-backups` has zero `*-pre-*` files: the offload script's
  `find -name '*-2*.db.gz'` matches pre-upgrade names while the
  per-instance KEEP globs never do, so every pre-upgrade snapshot is
  shipped to idc02 and deleted locally after size-verify — the idc02
  copy is the only rollback snapshot, which is why newest-per-bank
  retention there is correct.
- **Dry-run report (done-when):** real dirs → "no *-pre-* backup files
  found — nothing to do" (rc=0). Synthetic proof on the deployed
  script + real card corpus: older same-bank file kept under declared
  7d soak ("soak: eligible 2027-01-08 09:53" — card-close gate passed,
  soak anchored to newest matched card `updated`), `PRUNE` decision
  fires with `--soak-days 0`, newest-per-bank always kept. Full gate
  path verified for the offsite dir class.

## Residual design note (for reviewer, not changed)

`keep_newest_per_bank` retains the newest pre-upgrade snapshot per bank
indefinitely (until a newer upgrade supersedes it) — deliberate
rollback retention, bounded at one ~4-7G set per bank. After the next
mddb upgrade the previous set becomes non-newest and is pruned once
rollout cards are done + 7d soak — the card's done-when. If even the
newest offsite copy should be age-capped, that is a one-line policy
change in `ssot.mddb-retention.yml backup_files.pre_upgrade`; not done
here because it would weaken declared rollback retention without an
explicit decision.

## Deliverables

- `docs/ssot/jobs/mddb/2027-01-02-preupgrade-offsite-prune-coverage.yml`
  — trail doc with full verification evidence.
- This outcome doc. No script/SSOT/job changes — spec already satisfied
  by declared infra; 'no-op' posted to card comms.

## How to verify

```
ssh idc02 'systemctl --user list-timers mddb-pre-upgrade-prune.timer'
ssh idc02 'journalctl --user -u mddb-pre-upgrade-prune.service --since 2026-12-30 --no-pager | tail'
ssh idc02 'python3 ~/CascadeProjects/chaba/scripts/mddb/pre-upgrade-backup-prune.py'   # dry-run, rc=0
```

spec_coverage:
  - item: "Give offsite *-pre-* copies a prune path (options a/b/c; preferred a or c)"
    status: done
    note: "Already satisfied by declared idc02 leg of mddb-pre-upgrade-prune (option b outcome, deployed 2026-12-06) — verified live; see trail doc"
  - item: "Done when: next mddb upgrade's pre-snapshots on idc02 are pruned by a declared job"
    status: done
    note: "Declared job mddb-pre-upgrade-prune@idc02 (daily 05:10, --apply --notify) scans ~/mddb-backups-idc03 under ssot.mddb-retention.yml gates; non-newest files prune after card-close+7d soak — synthetic dry-run proved the PRUNE path"
  - item: "Verify with a dry-run report"
    status: done
    note: "Real-dir dry-run rc=0 ('no *-pre-* files') + synthetic two-file dry-run showing keep/soak/PRUNE decisions, run against deployed script on idc02"

lessons:
  - "Card premises go stale: this card claimed no prune path existed for idc02:~/mddb-backups-idc03, but the idc02 leg of mddb-pre-upgrade-prune has scanned it since 2026-12-06 — always check ssot.jobs.yml for a per-host leg before assuming single-host coverage."
  - "mddb-backup-offload's eligible list is `find -name '*-2*.db.gz'` (matches *-pre-* names via the version/date '-2'), while per-instance KEEP globs '$c'-2*.db.gz never match them — pre-upgrade snapshots are ALWAYS offloaded to idc02 and deleted locally; the offsite copy is the only rollback snapshot."
  - "pre-upgrade-backup-prune soak anchors to the LATER of file mtime and newest matched card's `updated` — card comms bumps (e.g. mddb-21914-fleet-rollout updated 2027-01-01) extend soak; a version's files can't prune until 7d after the last card touch."
  - "The prune job had never fired a real delete as of 2027-01-02 (every pre file was newest-per-bank); synthetic --dir dry-runs with backdated mtimes are the cheap way to prove gate behavior without touching live backups."
