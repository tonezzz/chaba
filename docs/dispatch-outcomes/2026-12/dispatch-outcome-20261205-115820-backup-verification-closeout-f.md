# dispatch-outcome — backup-verification closeout (OPS-1789)

Card: `backup-verification-declare-dell-backup-67dda5` — three items, all done.

## 1. /dell-backup/models declared

Live inspection on tony-dell: 33G in two dirs — `model-bench-dl/` (17G,
Qwen3-Coder-30B GGUF + dl.log, Nov 11) and `model-archive/` (17G,
`packed/ltx-video.tar.zst` + sha256 + empty `ollama/`, Oct 21–22).
`~/model-bench-dl` and `~/model-archive` are symlinks into it. This is the
deliberate overflow from the 2026-11/12 disk-pressure rebalance (card
`storage-rebalance-underused`), not residue. Declared in
`docs/ssot/infrastructure/ssot.disaster-recovery.yml` — Disk Layout item
now enumerates all `/dell-backup` top-level dirs, plus a dedicated
"/dell-backup/models — model payload overflow" item noting it is
archive-tier, single-copy, and NOT in any restic set (payloads are
re-downloadable). Nothing deleted.

## 2. Monthly restic check job — `dell-restic-check`

- `scripts/ops/dell-restic-check.sh` (new): iterates
  `/dell-backup/restic` + `/dell-backup/restic-fleet/{idc02,idc03,mn01,
  tony-macbook,tony-omen}`, sources each repo's own
  `~/.config/secrets/restic-*.env` for `RESTIC_PASSWORD`, overrides
  `RESTIC_REPOSITORY` to the **local** path (fleet envs carry sftp: URLs —
  no ssh loopback on-dell), runs `ionice -c3 nice -n10 restic check
  --read-data-subset=10%`, aggregates failures → exit 1. Missing mount or
  missing env/repo dir also fails. Log: `~/var/log/dell-restic-check.log`.
- `ssot.jobs.yml`: `on_calendar: '*-*-01 01:30:00'`, `persistent: true`,
  `timeout: 6h`, host `tony_dell`. Slot verified clear of the tony_dell
  calendar (nearest: Sun 02:00/06:00 restic legs, 03:30 daily pair,
  07:10–09:50 ansible block).
- Rendered: `systemd/generated/tony_dell/dell-restic-check.{service,timer}`.
- `ssot.audit.hosts.yml`: hand-added expected_services entries for the
  timer + service.
- Failure path: unit fails → timer-sentinel raises `timer-alert-*` card
  (standard path, no extra wiring).
- Install after merge: tony_dell repo-sync, then
  `render-jobs.py --host tony_dell --ids dell-restic-check --install`
  (render --install is local-only per known pitfall).

## 3. kk-external-backup failure — root cause found

`kk-external-backup.service` on tony-macbook failed 2026-12-01 21:01
(exit 1) after 1h44m. The 19:01 run cleanly skipped (drive absent); the
19:16 run found `/mnt/kk-exfat-ro`, copied ~45G/197G, then hit **11,794
read I/O errors** across contiguous file clusters (`P_AEY/`,
`WORK_DATA/`, `MACBOOK_DATA/` WAVs, `desktop_office/` TTFs); retries 2–3
died on `readdirent /mnt/kk-exfat-ro: input/output error`.

**Root cause: drive-level read failure on the exFAT volume** — bad
blocks / flaky USB link / filesystem damage, not a script or rclone bug.
The script behaved exactly as designed (rclone copy, retries, exit 1).
The volume was already flagged unclean in OPS-1554 (prior non-clean
unmount + USB reset + I/O errors).

Current state: drive is **not mounted** on tony-macbook now, so Sunday's
06:12 run takes the drive-absent path (DIAGNOSIS + exit 0) unless the
drive is re-attached. No manual run performed per spec.

Recommended fix (needs hands — raised as board request on the card):
re-seat/inspect the drive, `fsck.exfat` before trusting it; the
Persistent timer then self-heals since rclone dedups by size+modtime.
If errors recur on the same clusters, suspect enclosure/cable or image
the volume before more writes. Optional hardening noted in the job doc
(`--max-duration` so a degrading drive fails faster).

Full write-up: `docs/ssot/jobs/ops/2026-12-05-dell-backup-verification-closeout.yml`.

## Incidental fixes (pre-existing breakage on this branch)

- `docs/ssot/jobs/infrastructure/2026-12-05-ollama-kvquant-fleet-rollout.yml`:
  YAML syntax error (sequence items containing `: ` parsed as mappings)
  failing ssot-validate — reworded colons, content unchanged.
- `systemd/generated/tony_dell/`: deleted 14 stale unit pairs for
  `enabled: false` ansible-* jobs retired 2026-12-04 (GeneratedTree
  contract).
- Re-rendered full tree: picked up pending `opencode-models-verify
  --probe-all-routes` drift on tony_dell/idc02/idc03/con01/tony_omen.

## Verification

- `python3 scripts/render-jobs.py --check` → OK 233 jobs, 8 hosts
- `python3 tests/ops/test_render_jobs.py` → 35 tests OK (incl.
  GeneratedTree match)
- `node scripts/ssot-validate-all.mjs <changed files>` → all valid
- `bash -n scripts/ops/dell-restic-check.sh` → OK
- `restic check --help` on dell confirms `--read-data-subset` accepts `10%`
- ansible-lint: N/A — no ansible changes

## How to verify after merge

1. On tony_dell after repo-sync: `systemctl --user list-timers
   dell-restic-check.timer` shows `*-*-01 01:30`.
2. `systemctl --user start dell-restic-check.service` (optional early
   dry run) → check `~/var/log/dell-restic-check.log` for per-repo OK.
3. `grep -A5 'Disk Layout' docs/ssot/infrastructure/ssot.disaster-recovery.yml`
   lists models/.

lessons:
- ssot.jobs.yml env_file renders a single EnvironmentFile= — per-repo
  secrets with different passwords can't share one env_file; source each
  repo's own env file inside the script instead.
- Fleet restic env files carry sftp: RESTIC_REPOSITORY (writers' view);
  on-dell checks should override to the local path — no ssh loopback.
- ssot-validate-all.mjs accepts file args for targeted re-validation —
  the full 12k-file run takes ~80s.
- Unquoted `- item: text` inside a YAML sequence parses as a mapping and
  breaks on the NEXT line — another dispatch's job doc had this; watch
  for `key:`-looking text in plain sequence scalars.
- render-jobs.py never deletes stale generated units — enabled:false
  retirements leave orphans that fail GeneratedTree until the files are
  rm'd by hand.
