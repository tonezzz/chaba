# Dispatch outcome — omen-root-fs-28g-deleted-open-devin-files

Card: `omen-root-fs-28g-deleted-open-devin-files` (ref DEV-2266)
Date: 2026-12-13 · Runner: con01 dispatch worktree · Mode: read-only evidence over ssh tony-omen

## What was done

Re-verified the card's spec evidence live on tony-omen, corrected a
misinterpretation in the brief, and found the actual `/` leak without
needing sudo. Full write-up:
`docs/ssot/jobs/infrastructure/2026-12-13-omen-root-fs-deleted-open-evidence.yml`

## Findings

- **Spec numbers confirmed**: `df -h /` = 72% / 28G avail; podman
  graphroot = `/home/tony/.local/share/containers/storage`; `/home` 69%/128G.
- **lsof +L1 "14.4G" is inflated**: it sums SIZE/OFF per-fd, so mmap'd
  files held by many processes multi-count. Dedup by device:inode →
  **0.94G unique / 98 inodes**, all on `/`. Holders are ONE live
  devin-desktop instance (PID 636014, up since Dec 6) retaining deleted
  inodes of the previous version after today's 05:48 apt upgrade to
  3.17.16 — not "8+ stale PIDs ~0.5G each". Restart reclaims <1G;
  not worth killing live ACP sessions.
- **Real leak — `/var/tmp` = 28G** (world-readable, no sudo needed):
  - ~27G: 13 orphaned `container_images_storage*` podman pull-staging
    dirs, mtimes 2026-12-07 07:40–10:33, zero open handles — orphaned by
    the interrupted tei CUDA image pulls documented in
    `docs/reports/tei-eval-2026-12-07.md`.
  - 3.4G: stale `/var/tmp/pytest-of-tony/pytest-N` basetemps.
  - Minor: /var/lib/snapd 4.3G (11 disabled snap revisions), journal 729M.
- **Durable fix already landed**: `disk-remediate.yml` T1 podman image
  prune + volume report (c128579383a, ancestor of HEAD) — but it only
  covers graphroot images on /home, NOT /var/tmp staging/pytest/snap.

## Actions taken

- Evidence job doc committed in this worktree.
- Detailed findings + correction posted to card comms.
- Board request raised on the card: approve `/var/tmp` cleanup (~30G
  reclaim, / → ~40%) — options A/B/C, ★A recommended. Destructive op →
  gated on Tony.
- Follow-up card created via board-api:
  `disk-remediate-sweep-var-tmp-podman-pull-be06c1` (extend
  disk-remediate T1 to /var/tmp staging + pytest basetemp + snap report).

## How to verify

- `ssh tony-omen 'df -h /; du -sh /var/tmp; ls -d /var/tmp/container_images_storage* | wc -l'`
- `ssh tony-omen 'lsof +L1'` then dedup SIZE/OFF by DEVICE:NODE —
  unique total ≈0.94G.
- Job doc: `docs/ssot/jobs/infrastructure/2026-12-13-omen-root-fs-deleted-open-evidence.yml`

lessons:
- `lsof +L1` raw totals multi-count shared inodes — always dedup by DEVICE:NODE before quoting deleted-open sizes; mmap'd binaries inflate per-process sums ~15x.
- Podman pull-staging dirs `/var/tmp/container_images_storage*` leak when pulls are killed mid-flight (podman deletes on success; tmpfiles R! only cleans on boot) — a distinct leak class from graphroot image bloat.
- `/var/tmp` is often world-readable — "root-only /var" assumptions waste time; `du -sh /var/tmp` as the ssh user found a 28G leak with no sudo.
- devin-desktop apt upgrades under a running instance leave the old version's inodes deleted-open — harmless <1G, cosmetic on reap.
