# Dispatch outcome — backup-second-copy-sdb (OPS-2402), attempt 2 on con01

## VERIFY FIRST — is /dev/sdb actually degrading?

**No — not actively degrading.** Evidence gathered on tony-dell (smartctl
needs root; sudo is passworded, so used the smartd journal + kernel log,
same surfaces the prior assessment used):

- `journalctl -k` last 14d: **0** sdb/ATA/I/O-error lines.
- `smartmontools` journal last 14d on /dev/sdb: only routine
  `Airflow_Temperature_Cel` (52–61 °C) and `Spin_Up_Time` (114–130)
  variance — no Reallocated/Pending/Offline_Uncorrectable events.
- Prior card `hw-auto-tony-dell-sdb` ("Drive tony-dell sdb degrading")
  was assessed 2026-12-12 as a **false positive** (interface-level flag,
  media fine) and closed by Tony 2026-12-13.
- Drive: HGST HTS721010A9E630 Travelstar 7K1000, ~15 yr old — still worth
  the second copy, but there is no acute failure in progress.

**Restic freshness (primary repo /dell-backup/restic on sdb):**
critical daily (last 2026-12-14 03:30), home weekly (2026-12-13 02:03,
65.9 GiB snapshot), all timers armed under `systemctl --user`.

## The real gap (confirmed)

The lab dataset `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`
(gitignored, ~978 MiB / 6401 files, irreplaceable history) **is** inside
the weekly `home` snapshot — but the home tier had **zero off-host
copies**:

- `dell-restic-offsite-copy.sh` copies only `--tag critical` (+ fleet
  repos) to `sftp:tony@idc03:restic-offsite`.
- `restic-gdrive-mirror.sh` leg S2G runs `restic copy latest`, which
  always resolves to the **daily critical** snapshot (03:30 daily beats
  Sun 02:00 home) — home snapshots never reach gdrive either.

Attempt 1 (tony-dell, died with no exit record) had already run one
manual direct-to-offsite `restic backup` (tag `lab-data`, snapshot
`73a77d66`, 2026-12-14 13:50) — left on idc03, kept as a bonus copy; no
script/unit/commit survived.

## What shipped (commit 84403be8986 on dispatch branch)

- `ansible/files/tony-dell/local-bin/dell-restic-backup.sh` — new `lab`
  mode: backs up the lab `data/` dir into `/dell-backup/restic` with
  `--tag lab`, forget policy keep-daily 7 / weekly 4 / monthly 6.
- `ansible/files/tony-dell/local-bin/dell-restic-offsite-copy.sh` —
  added `copy_snaps main-lab ... lab` so the Sunday 06:00 offsite leg
  also copies latest-3 `lab` snapshots to `sftp:tony@idc03:restic-offsite`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new `dell-restic-lab` job,
  daily `*-*-* 04:30:00` (between critical 03:30 and gdrive-mirror ~06:47).
- `systemd/generated/tony_dell/dell-restic-lab.{service,timer}` —
  rendered via `scripts/render-jobs.py`; also re-rendered
  `gold-thb-usd-lab.service` (pre-existing manifest drift, spec had
  dropped the `--leg thb` jump_hazard lines without re-render).

## Deployed + verified live on tony-dell

- Scripts scp'd to `~/.local/bin/`, units to `~/.config/systemd/user/`,
  `daemon-reload` + `enable --now dell-restic-lab.timer` — next elapse
  2026-12-15 04:33 +07.
- First `dell-restic-lab.service` run hit a **stale restic lock**
  (PID 3945903 dead, lock from 13:49:55 — likely attempt-1 debris);
  `restic unlock` cleared 3 locks, re-run = `status=0/SUCCESS`.
  Primary snapshots `f46d65c5` + `0e522264` (962–963 MiB each).
- `dell-restic-offsite.service` run: lab snapshots copied to idc03 —
  offsite repo now holds `5bc1df1c` + `e70512a6` (tag `lab`) plus
  attempt-1's `73a77d66` (tag `lab-data`). Repo `~/restic-offsite` on
  idc03 = 42 G.
- **Restore-test PASS**: `restic -r sftp:tony@idc03:restic-offsite
  restore e70512a6 --include .../fred_DFII10.csv` → sha256
  `854b50d7b68d905ab6ae03f52348bd36d073a52af16258b601999a7d57d10f44`
  identical to the live file (5990 lines).

## Follow-up filed

OPS-2410 `gdrive-s2g-mirror-copies-only-latest-sna-ab6210` — the rest of
the home tier (~65 GiB) still has no gdrive copy (same `latest`-only
copy-spec gap); options idc03 vs gdrive documented, recommendation gdrive
if quota allows.

## How to verify

- `ssh tony-dell 'systemctl --user list-timers dell-restic-lab.timer'`
- `ssh tony-dell 'set -a;. ~/.config/secrets/restic-dell.env;set +a;
  restic -r /dell-backup/restic snapshots --tag lab'`
- `ssh tony-dell 'set -a;. ~/.config/secrets/restic-offsite.env;set +a;
  restic -r sftp:tony@idc03:restic-offsite snapshots --tag lab'`
- Card comms on `backup-second-copy-sdb` carry the full trail.

lessons:
- `restic copy latest` resolves to the single newest snapshot — with
  mixed-tag repos (daily critical + weekly home) it silently starves
  every non-newest tag; per-tag `--tag` copy legs are required.
- tony-dell sudo is passworded but `sudo -n journalctl` is NOPASSWD —
  smartd/kernel journals are the no-root SMART surface; `smartctl`
  itself needs root.
- Dead dispatch units can leave live side-effects: attempt 1's manual
  restic backup completed at 13:50 AFTER the unit was declared gone —
  always check host logs/repos for predecessor debris before re-doing work.
- Stale restic locks survive killed runs — `restic unlock` before
  re-running; exit 11 = repository locked.
- `restic copy` pack counts can be near-zero when another writer already
  deposited the same chunks — verify via `snapshots`/`restore`, not pack math.
