# Dispatch outcome — backup-second-copy-sdb (OPS-2402)

## Verify-first result

- **sdb is NOT actively degrading.** `/dev/sdb` (HGST HTS721010A9E630, `/dell-backup`)
  shows 0 kernel ATA/sdb/I/O errors in 30d and zero non-routine smartd attribute
  changes in 30d (only temp/spin-up/power-on counter noise). This matches the
  closed `hw-auto-tony-dell-sdb` verdict — the `interface_crc_errors` flag is
  interface-level; media is healthy and backups land daily. `smartctl` itself
  could not run (device nodes are root:disk, no NOPASSWD sudo rule) — smartd +
  journal are the working watch path.
- **Restic freshness:** critical daily OK through 2026-12-13 03:30; home weekly
  OK 2026-12-13 02:03 (65.9GiB). Exception: today's critical run (12-14 03:30)
  FAILED — `disk quota exceeded` writing a temp pack to `/tmp` (tmpfs 7.5G was
  full at the time, now drained to ~1G). Transient; next run 12-15 03:30.
  Documented in the job trail doc.

## What changed

A second restic repo off sdb **already existed**: `dell-restic-offsite-copy.sh`
(weekly Sun 06:00) copies critical-tagged main snapshots + all fleet repos to
`sftp:tony@idc03:restic-offsite` (40 snapshots, newest 12-13, repo 41G, idc03 has
105G free). The actual gap: lab data
(`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`, ~978MiB,
gitignored) exists only in the 65–102GiB home-tier snapshots — too big to copy
wholesale to idc03 — so it had **no off-sdb copy at all**.

Fix (one file): added a lab-data leg to
`ansible/files/tony-dell/local-bin/dell-restic-offsite-copy.sh` — a direct
`restic backup` of the lab dir into the same offsite repo with `--tag lab-data`.
Weekly cadence rides the existing `dell-restic-offsite.timer` (no new units, no
ssot.jobs.yml changes); `--group-by host,tags` prune gives it its own retention
group. Deployed to `~/.local/bin/` (converged by `ansible:tony-dell-base.yml`;
next nightly converge is idempotent once merged).

Also updated `docs/ssot/ssot.backup-repos.yml` (restic-tony-dell-offsite note)
and wrote the trail doc
`docs/ssot/jobs/infrastructure/2026-12-14-dell-restic-lab-offsite.yml`.

## Done-when evidence

- Snapshot on second host: **73a77d66**, host tony-dell, tag lab-data,
  2026-12-14 13:50, 962MiB / 6401 files, on `sftp:tony@idc03:restic-offsite`.
- Restore-test: `restic restore 73a77d66 --include '*gold-thb-usd-causality/data/aligned.csv'`
  → restored file is **byte-identical** to the live
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/aligned.csv`
  (111,008 B). Full evidence posted to card comms.

## Verify

```
restic -r sftp:tony@idc03:restic-offsite snapshots --tag lab-data
# (RESTIC_PASSWORD from ~/.config/secrets/restic-offsite.env on tony-dell)
```

Next full run: Sun 2026-12-20 06:00 via `dell-restic-offsite.timer`.

## Notes / follow-ups

- If the /tmp-full EDQUOT recurs on the 03:30 critical leg, consider `TMPDIR`
  on a real disk for restic units — flagged on the card.
- Home-tier snapshots still have no off-sdb copy by design (too big for idc03);
  the lab dir was the irreplaceable subset called out by the card. Other
  gitignored data dirs could get the same treatment if wanted.

lessons:
- tmpfs /tmp on tony-dell is 7.5G with usrquota — a full /tmp surfaces as EDQUOT ("disk quota exceeded"), not ENOSPC; restic temp-pack writes fail the whole backup leg. Check `df -h /tmp` first when a restic run dies on "quota exceeded".
- The dell offsite restic leg already copies critical+fleet to idc03 weekly — before building a "second copy," audit `dell-restic-offsite-copy.sh`'s tag filters; `--tag critical` silently excludes the home tier (and everything only it contains).
- `smartctl` on tony-dell needs root and there is no NOPASSWD rule — SMART verification runs through smartd journal + `journalctl -k` error counts instead.
- `restic ls <snap> | grep` on a 65GiB home snapshot takes minutes; it does work for proving a path is inside a snapshot.
- Dispatch worktrees on tony-dell: ~/.local/bin scripts are repo-canonical under ansible/files/tony-dell/local-bin/ — edit there, install with `install -m 0755`, and the manifest drift check compares against origin/master (temporary drift until merge is expected).
