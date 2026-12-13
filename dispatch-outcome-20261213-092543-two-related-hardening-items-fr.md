# Dispatch outcome — backup-file-tier-restore-proof (OPS-2257)

Card: `backup-file-tier-restore-proof` — two hardening items from the
2026-12-13 backup assessment. Worktree:
`dispatch-wt-20261213-092543-two-related-hardening-items-fr`, branch
`dispatch/20261213-092543-two-related-hardening-items-fr`, commit
`ebbc1cf2176` (not pushed, per dispatch rules).

## What changed

### 1. File-tier restore proof leg — `scripts/ops/restic-restore-drill.sh`

New `file_tier_check()` runs inside the existing drill (one drill, one
comms post, per card preference) before restic candidate enumeration.
For each declared mirror SYNC leg (`name|type|src|dst`, same spec format
as `restic-gdrive-mirror.sh` `build_sync_legs()`):

- Specs sourced from `RESTIC_DRILL_SYNC_LEGS`, else the mirror's
  `~/.config/restic-gdrive-mirror.env` `RESTIC_GDRIVE_SYNC_LEGS`
  (set-but-empty disables, same as the mirror), else built-in defaults
  identical to the mirror's four legs: mddb-backups-idc03,
  secrets-backup, obsidian-vault, ansible-vault.
- `remote_newest()` lists the gdrive dst via `rclone lsjson
  --recursive --hash` and returns the newest objects
  (`RESTIC_DRILL_FILETIER_CANDIDATES`, default 8).
- The drill verifies the newest remote object **that has a
  producer-side counterpart** (`src_meta`: local stat / ssh stat /
  rclone lsjson). Verification tiers: `rclone cat | md5sum` pull-verify
  ≤64MiB ("pull-verified"), stored gdrive MD5 vs source md5sum ≤4GiB
  ("md5-ok"), size+mtime sanity above. Source-newer-than-remote →
  LAG, not FAIL (mirror heartbeat owns freshness). All-SKIP → file-tier
  SKIP, never PASS.
- Orphan handling: ssh legs stage via `rsync -a` **without `--delete`**
  then `rclone sync` staging→dst, so remote objects whose producer file
  was deleted persist in gdrive permanently. Candidates iterate
  top-K and count skipped orphans ("+N orphan(s) skipped"); K exhausted
  with only orphans → FAIL.
- Verdict appends ` || file-tier <STATUS>: <detail>` to the same
  board-api `/comment` post and escalates headline verdict + exit code
  to FAIL. `emit_run`/heartbeat untouched; `excluded_jobs` unchanged.

Bugs caught in self-review and fixed before commit:
- `while read` stdin-eating: `ssh` inside `src_meta` inherited the
  candidate-listing herestring and consumed remaining lines → fixed
  with `ssh -n` + `</dev/null` at the call site.
- Remote-config gate hard-required `gdrive:` even for non-gdrive test
  legs → now per-leg remote membership via `rclone listremotes`.

### 2. Cadence quarterly → monthly — `docs/ssot/infrastructure/ssot.jobs.yml`

`restic-restore-drill` `on_calendar` `*-01,04,07,10-01 06:30:00` →
`Sun *-*-01..07 06:30:00` (first Sunday, verified via
`systemd-analyze calendar`); name/note updated ("relax back once
proven boring"). Regenerated: `systemd/generated/tony_dell/
restic-restore-drill.{timer,service}`, `docs/ssot/generated/jobs.
{tony_dell,idc02}.yml` — the catalog re-render also picked up
pre-existing drift for 5 already-declared jobs (mddb-backup-remote-
retention, backup-heartbeat-watchdog, portfolio-my-page,
set-factsheet-harvest, set50-factsheet-collect); faithful renders, kept.
Also updated `docs/ssot/ssot.backup-repos.yml` excluded_jobs comment
and `docs/kb/restore-runbook.md`.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-13-backup-file-tier-
restore-proof.yml`.

## Live finding → follow-up card

The real run proved the check AND surfaced a mirror bug: the newest
object in `gdrive:chaba-mddb-backups/` (`mddb-20261122-0230.db.gz`)
has no counterpart on idc02 — deleted by `mddb-backup-remote-retention`
but retained forever via staging (no `--delete`, no cleanup). The gdrive
"hot" tier therefore grows unboundedly, partially defeating the
retention card's bound. Carded as **OPS-2260**
(`gdrive-mirror-staging-orphan-accumulation`, backlog, medium).

## Verification

- `bash -n` clean; `render-jobs.py --check` OK (483 jobs, 8 hosts);
  all touched YAML parses; pre-commit SSOT validation passed.
- Local rclone-backend functional tests: pull-verified PASS,
  size-mismatch FAIL, source-newer LAG, absent-counterpart,
  orphan-skip PASS, all-orphan FAIL (exit 1) — all exercised.
- **Real run vs live legs** (comms to local sink, restic leg skipped):
  - mddb-backups-idc03: **PASS md5-ok** `mddb-cms-20261211-0233.db.gz`
    (1.5G, +1 orphan skipped)
  - secrets-backup: **PASS pull-verified** `secrets-20261213-0301.tar.age` (119K)
  - obsidian-vault: **PASS pull-verified** `obsidian-vault-20261213-030043.tar.gz` (240K)
  - ansible-vault: **LAG** `host_vars/tony-dell/vault.yml` (src newer — next mirror run lands it)
  - File-tier overall PASS; FAIL-escalation path also verified (exit 1 on file-tier FAIL with restic SKIP).

## How to verify after merge

1. `render-jobs.py --host tony_dell --ids restic-restore-drill --install`
   on tony-dell post repo-sync (per job note); timer fires first Sunday
   06:30.
2. Manual smoke: `RESTIC_DRILL_REPOS=" " bash scripts/ops/
   restic-restore-drill.sh` on tony-dell — file-tier legs run against
   live gdrive; comms posts to `gdrive-dr-backup-tier`.
3. `journalctl --user -u restic-restore-drill.service` +
   `~/var/log/restic-restore-drill.log`.

lessons:
- ssh inside a `while read` loop eats the loop's stdin — use `ssh -n` or `</dev/null` on every command in the loop body.
- Mirror ssh legs stage without `--delete`: remote orphans are permanent, so "verify newest remote object" must iterate to the newest object WITH a source counterpart.
- render-jobs-catalog.py regenerates ALL hosts — expect unrelated-but-faithful drift pickups for jobs declared since the last catalog render; verify each added job exists in ssot.jobs.yml before committing.
