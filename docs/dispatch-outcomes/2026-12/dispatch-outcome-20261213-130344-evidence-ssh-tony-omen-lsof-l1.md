# Dispatch outcome — omen-root-fs-28g-deleted-open-devin-files (attempt 2)

Card: `omen-root-fs-28g-deleted-open-devin-files` (DEV-2266), review_kind=verify.
Runner: idc02 dispatch worktree. Prior attempt (con01) verified the spec
evidence, found the real `/` leak was `/var/tmp` podman pull-staging (~28G),
got Tony's "proceed", and the cleanup already landed — `/` is now **44% /
55G avail** (was 72%/28G). This attempt ran the remaining "devin-des reap"
forensics the 12:57 sweep note asked for.

## What I found (live `ssh tony-omen 'lsof +L1 -nP'`, 271 fd rows)

- **98 unique dev:inode deleted-open files = 0.94 GiB** — the raw per-fd
  sum is 14.38 GiB, which is exactly the "~14.7GiB in every
  disk-remediate assessment" phantom the sweep note flagged. The metric
  sums SIZE/OFF per fd; one shared inode held by dozens of fds
  multi-counts ~15x.
- **All material holders belong to ONE live devin-desktop instance**
  (main PID 636014, up since Dec 6, windsurf 3.16.16). The deleted inodes
  are its pre-upgrade install files (`/usr/share/devin-desktop/*`:
  node_modules.asar 270M, devin bin 257M, main bin 215M,
  language_server 120M) pinned after today's 3.17.16 apt upgrade.
  Children include live `devin acp` agent processes.
- **No stale devin-des* PIDs exist** — the original "8+ PIDs ~0.5G each"
  was the same per-fd inflation artifact.
- Non-devin holders are trivial: dbus-daemon deleted binary (236KiB),
  pipewire memfds, chromium /tmp shm.

## Verdict: no TERM

Reclaiming <1GiB requires killing the user's interactive desktop and its
live ACP sessions — not worth it at 44% disk. Bytes self-release on the
next natural devin-desktop restart/upgrade. Nothing to reap.

## Changes (this branch)

- `ansible/playbooks/disk-remediate.yml` — the `lsof +L1` probe awk now
  dedups on `$6:$9` (device:node) before summing SIZE/OFF; report line
  relabelled "N inodes ~XMiB (lsof +L1 dedup dev:inode)". Verified by
  replaying the captured omen output: `271 15438997233` → `98 1008617475`.
  `ansible-playbook --syntax-check` clean; `disk_delopen_*` is report-only
  telemetry (not in status JSON, gates nothing).
- Carried attempt-1's unmerged deliverables verbatim into this branch:
  `docs/ssot/jobs/infrastructure/2026-12-13-omen-root-fs-deleted-open-evidence.yml`
  + `dispatch-outcome-20261213-102930-...md` (its push was rejected
  non-FF; identical blobs merge cleanly if merge-sweep also lands it).
- New job doc:
  `docs/ssot/jobs/infrastructure/2026-12-13-omen-devin-des-reap-verdict.yml`.

## Durable state

- podman image prune T1: landed earlier (c128579383a), verified at L394.
- `/var/tmp` sweep follow-up card exists:
  `disk-remediate-sweep-var-tmp-podman-pull-be06c1`.
- tei-* quadlets dormant — images re-pull on re-enable (accepted).

## How to verify

- `ssh tony-omen 'lsof +L1 -nP | awk "NR>1{print \$6,\$9,\$7}" | sort -u | wc -l'`
  ≈ 98; dedup-aware byte sum ≈ 1.0GB.
- `df -h /` on omen = 44%/55G.
- After next disk-remediate run, the assessment line should read
  ~"98 inodes ~962MiB" instead of "271 files ~15000MiB".

lessons:
- `lsof +L1` SIZE/OFF sums per-fd — always dedup by device:node before
  reporting "deleted-open bytes"; shared mmap'd binaries inflate ~15x.
- "N stale PIDs holding X each" hypotheses from lsof output usually
  collapse to one live instance's shared inodes — check ppid tree before
  proposing kills.
- Killing a user's interactive desktop to reclaim <1G is never the right
  trade; upgrade-under-running-app deleted inodes self-release on the
  next natural restart.
- Dispatch branches that fail auto-merge still carry the deliverables —
  `git fetch origin dispatch/<branch>` + `git checkout FETCH_HEAD -- <paths>`
  salvages them into the retry worktree.
