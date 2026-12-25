---
title: Disk Pressure — Assess / Verify / Fix with Ansible
description: Standard gated procedure for disk-space incidents — dry-run first, thresholds from SSOT, rebuildable-cache-only cleanup, explicit opt-in before any mutation
tags: [ansible, disk, runbook, sop, remediation, infrastructure]
created: 2026-11-26
updated: 2026-12-25
category: operations
status: verified
last_verified: 2026-12-25
verification_method: MED-3305 local ansible --check plus fixture unit tests; earlier dry-run validated on tony-macbook (Linux play) and kk-mac (macOS audit play)
scope: Linux fleet hosts via disk-remediate.yml; macOS member devices audit-only
owner: tony
related:
  [
    ansible/playbooks/disk-remediate.yml,
    ansible/playbooks/disk-headroom.yml,
    ansible/playbooks/disk-dig.yml,
    ansible/playbooks/archive-offload.yml,
    scripts/ada/disk-trend-watch.py,
    docs/kb/disk-space-management.md,
    docs/ssot/jobs/infrastructure/2026-11-26-ansible-disk-standard.yml,
    docs/ssot/jobs/infrastructure/2026-12-06-disk-response-playbooks.yml,
  ]
search_keywords: [disk pressure, disk space, df headroom, uv cache, pip cache, journal vacuum, chrome service worker cache, sessions.db vacuum, disk-dig, archive-offload, rclone, ansible disk-remediate, dry run, disk-headroom, disk-trend-watch]
---

# Disk Pressure — Assess / Verify / Fix with Ansible

**Abstract**: The standard way to handle a disk-space alert. `disk-headroom.yml`
already covers **assess** (df probe, reports, board alerts) and
`disk-trend-watch.py` turns trends into cards. `disk-remediate.yml` adds the
missing **verify → fix** half. It is **dry-run by default**: nothing is deleted
unless `-e disk_remediate_apply=true` is passed, an explicit `--limit` names
the host, and either pressure is present or the operator explicitly opts into
cache cleanup.

## The responder loop (OPS-2013, 2026-12-06)

A `disk-auto-*` card now has a fixed three-command response — no manual
ssh+du sessions:

```bash
# 1. DIAGNOSE — read-only whale-hunt: df + du top-dirs live-annotated +
#    nest-worker breakdown + recent-big-files -> reports/ansible-benchmark/disk-dig/<ts>/
ansible-playbook -i inventory/hosts.yml playbooks/disk-dig.yml --limit <host>

# 2. RECLAIM caches — dry-run first, then apply
ansible-playbook -i inventory/hosts.yml playbooks/disk-remediate.yml \
  --check --diff --limit <host>
ansible-playbook -i inventory/hosts.yml playbooks/disk-remediate.yml \
  --limit <host> -e disk_remediate_apply=true
# explicit user-cache cleanup without waiting for pressure adds:
#   -e disk_explicit_cache_cleanup=true

# 3. ARCHIVE big cold data — rclone copy -> rclone check (0-diff gate)
#    -> delete; NEVER deletes without a clean check
ansible-run.sh playbooks/archive-offload.yml --limit <host> \
  -e offload_src=<abs path> -e offload_dst=gdrive:Chaba-Archive/<name>-<date>
# real run adds: -e offload_apply=true -e offload_card=<id>
```

`archive-offload.yml` requires `--limit` always, `offload_apply=true` plus
`offload_card=<id>` for the destructive path, and preflights rclone + remote
reachability. `offload_prune` can narrow the delete to a subdirectory (the
frigate case: archive `frigate/` but delete only `frigate/storage/`).

## The three phases

| Phase | Owner | What it does |
| --- | --- | --- |
| Assess | `disk-headroom.yml` / `disk-trend-watch.py` | Probe df, write reports, raise board cards on trend |
| Verify | `disk-remediate.yml` (default) | Re-probe **live** df, resolve SSOT ceiling + 15 GiB floor, size rebuildable caches, decide `needs_fix` |
| Fix | `disk-remediate.yml` (`-e disk_remediate_apply=true`) | Purge only caches above their cap, then re-probe; escalate to a human if still over |

**Verify the current `df` before acting on a trend card** — a "critical" card
may have self-healed while the watcher was unable to probe the host. This is
exactly what happened with `disk-auto-macbook-root` and
`disk-auto-kk-mac-System-Volumes-Data` on 2026-11-26.

## Thresholds

- Root usage ceiling: per-host `expected_resources.max_root_disk_percent` from
  `docs/ssot/infrastructure/ssot.audit.hosts.yml`, default **90%**.
- Absolute floor: **15 GiB** available on `/` (matches the `mddb-backup` guard).
- `needs_fix` is true when **either** threshold is breached.

## Safe cleanup candidates (Linux only)

| Target | Cap | Action |
| --- | --- | --- |
| `~/.cache/uv` | 8 GiB | `uv cache prune --force` (rebuildable via `uv sync` / `uv pip install`; prunes dangling entries even when a long-lived `uv run` daemon holds the cache lock) |
| `~/.cache/pip` | 1 GiB | `python3 -m pip cache purge` |
| `~/.npm/_npx` | 1 GiB | remove the exact fixed cache directory (not covered by `npm cache clean`) |
| HF hub v1 `~/.cache/huggingface/hub/blobs` | explicit-only | remove only real blob files older than `disk_hf_orphan_min_age_days` with missing/empty `.refs`; shard directories and referenced model blobs are never removed |
| `/var/log` (journal) | 2 GiB | `journalctl --vacuum-size=500M` |
| Chrome `Service Worker/CacheStorage` | 5 GiB total | `find -mtime +7d -delete` (HA PWA lesson 2026-12-06: cache regrows — sweep is recurring, not one-shot). Proactive bound: `chrome-sw-cache-gc` job (6-hourly on tony_dell/tony_omen) trims to 5 GiB cap even without disk pressure — see `docs/ssot/jobs/infrastructure/2026-12-07-chrome-sw-cache-gc.yml` |
| `~/.local/share/devin/cli/sessions.db` (+wal/shm) | needs-fix only | `VACUUM` after `wal_checkpoint(TRUNCATE)` — **double-gated**: `fuser` must show no live process AND post-cleanup avail must exceed db size + `disk_devin_vacuum_headroom_gib` (default 2 GiB; VACUUM needs ~1× db temp space) |

Never user documents. Never personal caches on macOS member devices. Root-owned
files under `$HOME` are counted and — when `-e disk_escalate_card=<id>` is
passed — posted to that board card as an escalation comment; they are never
auto-deleted. If cleanup does not bring the host under threshold,
**escalate to the owner** — this playbook deliberately has no destructive
fallback.

## Procedure

Run from `chaba/ansible/` with the repo vault password exported:

```bash
export ANSIBLE_VAULT_PASSWORD_FILE=~/.ansible/vault-pass.txt
```

### 1. Verify (always do this first, read-only)

```bash
ansible-playbook -i inventory/hosts.yml playbooks/disk-remediate.yml \
  --check --diff --limit tony-macbook
```

Read the `Report assessment` line: `root=…% avail=…GiB ceiling=…% floor=…GiB
needs_fix=…`. `changed=0` everywhere confirms a true dry run.

### 2. Fix (pressure cleanup, or approved explicit user-cache cleanup)

```bash
ansible-playbook -i inventory/hosts.yml playbooks/disk-remediate.yml \
  --limit tony-macbook -e disk_remediate_apply=true
```

`--limit` is **mandatory** when applying; the play fails fast otherwise. To be
extra conservative, add `--skip-tags fix`.

For an operator-approved cache cleanup when `needs_fix=false`, add
`-e disk_explicit_cache_cleanup=true`. This widens only the per-user
cache classes (uv/pip/go/npm/pnpm plus npm `_npx`); Hugging Face orphan
pruning is explicit-only and still refuses shard directories, fresh files,
and any blob with a non-empty `.refs` sidecar. System/journal, podman,
Chrome, worktree-GC, and sessions.db VACUUM behavior stays pressure-gated.

### 3. Confirm

The play re-probes `/` after cleanup. Independently confirm:

```bash
ssh tony-macbook 'df -h /'
```

Then close or update the triggering board card with the before/after evidence.

## macOS member devices (kk-mac)

The second play is **audit-only** — it probes
`/System/Volumes/Data` and reports headroom, with `become: false` and no fix
tasks. Do not add cleanup for these hosts without owner sign-off.

kk-mac's inventory entry carries an explicit
`ansible_ssh_private_key_file: ~/.ssh/id_ed25519_opencode`. This is required
because Ansible connects to the Tailscale IP directly, so the `Host kk-mac`
alias in `~/.ssh/config` is never consulted. The global `become = True` in
`ansible.cfg` is overridden per play, so no sudo password is needed.

## Known gaps

- `disk-trend-watch.py` still resolves user `tony` against kk-mac's IP while
  inventory expects `kkkakk` + the opencode key, so its kk-mac history has
  only unreachable samples and cards can go stale. Use the playbook's live
  probe as the authority until the watcher is fixed.
- The df probe reads `/` only on Linux; `/data` (Docker/HF cache) is covered
  by `docs/kb/disk-space-management.md` and `disk-headroom.yml` separately.

## Rollback

All cleanup targets are rebuildable caches — no byte-for-byte restore, but no
user data loss. Repopulate with the project's normal install/build step. The
playbook changes are a new file plus one inventory line; revert them with git.

## Validation history

### 2026-12-25 (MED-3305 explicit cache mode)

- `ansible-playbook --syntax-check` with ansible-core 2.17.14: clean.
- Local `--check --diff --limit localhost`: 27 ok / 0 failed; explicit-cache
  check run: 28 ok / 0 failed, all mutation tasks skipped in check mode.
- `tests/ops/test_disk_remediate_cache_cleanup.py`: 4/4 pass against a
  temporary HF v1 fixture; orphan plus sidecars removed, shard directory,
  referenced blob, and fresh download preserved.

### 2026-11-26

- `ansible-playbook … --check --limit tony-macbook` → `root=62% avail=83.3GiB
  needs_fix=False`, no changes.
- `--limit idc02,con01` → `74% / 77.3GiB` and `60% / 118.5GiB`, SSOT ceiling
  resolved, no changes.
- `--limit kk-mac` → `86% / 62 GiB` on the data volume, audit-only, reachable.
