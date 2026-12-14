# P0 Phase 4b — JevOS provisioning check plan (con01, DRAFT)

**Status:** DRAFT / REVIEWABLE. **NOT EXECUTED.** No spend. No promotion. No adoption.  
**Date:** 2026-12-03  
**Target:** `con01` (Contabo VPS, 100.72.146.39, tony, rootless podman; inventory `chaba/ansible/inventory/hosts.yml`)  
**Goal:** make JevOS v5 choice-arm reachable at `http://127.0.0.1:8017/health` on con01 for P0 preconditions, only after explicit approval and provenance pinning.

## 0. Read-only preflight (observed 2026-12-03)

### con01 (target)
- Uptime/load: 1d 20:43, loadavg 4.66
- Mem: 23Gi total, 4.8Gi used, 18Gi available; swap 0B
- Disk: 290G, 159G used, 132G avail (55%)
- `~/jev-bench/jev/jev`: **absent**
- `~/.config/systemd/user/jevos.service`: **absent**
- `127.0.0.1:8017/health`: **connection refused**
- `*rolecond*` / `ncm-code-blocks`: absent before Phase 4c; Phase 4c artifacts synced+verified 2026-12-03
- `~/.config/secrets/openrouter.env`: **absent**

### idc03 (reference, read-only)
- `jevos.service`: active, MainPID 653805, MemoryCurrent ~13MB
- `/health`: ready, `model=jevos-v5`, fingerprint `d6c9958f24d8c5aa698625ae743cf93fadb22eba84ef7dde7580b7558e8bc94b`
- Unit: managed by `chaba/ansible/playbooks/jevos-service.yml`; `ExecStart=/home/tony/jev-bench/jev/jev serve`
- Memory drop-in: `chaba/ansible/playbooks/idc03-memory-guard.yml` (`MemoryHigh=1200M MemoryMax=1600M OOMScoreAdjust=500`) — **idc03-specific, do not blindly apply to con01**
- Bundle observed: `/home/tony/jev-bench/jev` ~755M; contains `jev` ELF, OpenVINO libs, `model/`, licenses
- `jev` binary sha256 (observed idc03): `7afd875c75a9d441c00dc73368d1ef19066b25ccd8307377b14aef357890be77`

> **Not a provenance claim:** idc03 observation is reference only. Con01 provisioning requires an approved source/fingerprint/pin before copying.

## 1. Hard gates / approvals (before any mutating step)

- [ ] **Explicit approval** to provision JevOS on con01 (file writes + user service install/start).
- [ ] **Approved source of truth** for JevOS v5 bundle/binary/model (release artifact, signed/checksummed source, or approved copy-from-idc03 decision). Record sha256 manifest.
- [ ] **Fingerprint pin**: expected `/health` model/fingerprint after start (reference idc03: `jevos-v5`, `d6c9958f...`).
- [ ] **No spend / no provider calls** in this phase.
- [ ] **Rollback plan** confirmed (disable/stop unit, remove managed unit/drop-in, keep bundle unless approved to delete).
- [ ] **Quiet-host snapshot** not required for provisioning alone, but required before any P0 run.

## 2. Ansible-first guardrails

- Controller: `tony-dell:/home/tony/CascadeProjects/chaba`
- Config: `ANSIBLE_CONFIG=ansible/ansible.cfg`
- Inventory: `-i ansible/inventory/hosts.yml`
- Always: `--limit con01`
- Preview: `--check --diff --limit con01` before any real run
- No secrets in CLI/chat/YAML; `no_log: true` if any secret is ever involved (none expected here)
- Backup/record before mutating; recheck after
- Do not run `idc03-memory-guard.yml` against con01 without review (idc03-specific bounds)

## 3. Existing automation (reviewed)

| File | Relevance | Con01 gap |
|---|---|---|
| `chaba/ansible/playbooks/jevos-service.yml` | Installs user systemd unit, stops ad-hoc jev, enables/starts, verifies `/health` | **`hosts: idc03` hardcoded**; assumes bundle exists at `/home/tony/jev-bench/jev` |
| `chaba/ansible/playbooks/idc03-memory-guard.yml` | Adds jevos memory drop-in on idc03 | idc03-specific; con01 has 23Gi/0B swap — needs separate decision |
| `chaba/ansible/playbooks/archive/jevos-migrate.yml` | Historical migration context | Archive; review only, do not run blindly |

## 4. Draft provisioning sequence (NO EXECUTION)

### Phase 4b.1 — Read-only checks (safe now)

```bash
cd /home/tony/CascadeProjects/chaba
ANSIBLE_CONFIG=ansible/ansible.cfg ansible con01 -i ansible/inventory/hosts.yml -m shell -a \
  'set -eu; echo HOST=$(hostname); uptime; free -h; df -h /; \
   ls -ld /home/tony/jev-bench /home/tony/jev-bench/jev /home/tony/.config/systemd/user/jevos.service 2>&1 | tail -n +1; \
   ss -ltn | grep :8017 || echo port_8017_absent; \
   curl -sS -m 3 http://127.0.0.1:8017/health || echo health_unreachable; \
   systemctl --user status jevos.service --no-pager 2>&1 | tail -n +1 || true'
```

### Phase 4b.2 — Bundle provenance + transfer (approval required)

**Decision needed:** approved source for `jev-bench/jev` bundle. Options (pick one, record hashes):
1. **Approved copy from idc03** (same artifact) — rsync/copy with checksum; requires explicit approval and integrity manifest.
2. **Approved release artifact** — download from approved source with pinned checksum/signature; no ad-hoc URL.
3. **Rebuild from source** — out of scope unless separately planned.

**Minimum pin set before transfer:**
- `jev` binary sha256
- model dir manifest (file list + sha256, or tarball sha256)
- OpenVINO/lib files sha256 or bundle sha256
- expected `/health` fingerprint/model

**Draft check-mode transfer sketch (after approval + source pin):**
```bash
# EXAMPLE ONLY - DO NOT RUN without approved source/hashes
# Option 1 shape: controller-staged, checksum-verified copy
ANSIBLE_CONFIG=ansible/ansible.cfg ansible-playbook -i ansible/inventory/hosts.yml \
  /path/to/draft-jevos-bundle-sync-con01.check.yml --check --diff --limit con01
```

Suggested draft playbook responsibilities (to be written after source decision):
- `ansible.builtin.file` create `/home/tony/jev-bench/jev` (0700/0755 as appropriate)
- `ansible.posix.synchronize` or `ansible.builtin.copy` bundle with checksum
- post-copy sha256 verification of `jev` and manifest
- no service start yet

### Phase 4b.3 — Service unit install (approval required)

`jevos-service.yml` is idc03-hardcoded (`hosts: idc03`). For con01, **do not run as-is**. Draft options:
- **A (preferred, minimal):** create a parameterized copy `jevos-service-con01.check.yml` with `hosts: "{{ target_hosts | default('con01') }}"` and same unit/health checks; review diff against original.
- **B:** temporarily generalize original playbook — requires careful review to avoid affecting idc03 behavior.

**Draft unit (same as idc03, review before use):**
```ini
# Managed by chaba/ansible (jevos-service-con01.check.yml). Do not edit on host.
[Unit]
Description=JevOS v5 OpenVINO /v1/systemone decision lane
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/tony/jev-bench/jev
ExecStart=/home/tony/jev-bench/jev/jev serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

**Check-mode:**
```bash
ANSIBLE_CONFIG=ansible/ansible.cfg ansible-playbook -i ansible/inventory/hosts.yml \
  /home/tony/tony-projects/ncm-code-blocks/devjev/p0-phase4b-jevos-service-con01.check.yml \
  --check --diff --limit con01
```

### Phase 4b.4 — Post-install verification (read-only after service is up)

```bash
# Read-only verification
ANSIBLE_CONFIG=ansible/ansible.cfg ansible con01 -i ansible/inventory/hosts.yml -m shell -a \
  'systemctl --user is-active jevos.service; \
   curl -sS -m 5 http://127.0.0.1:8017/health; \
   ss -ltn | grep :8017 || true'
```

Expected: active, health 200, JSON includes `status=ready`, `model=jevos-v5`, fingerprint matches approved pin.

### Phase 4b.5 — Optional memory/confinement review (separate decision)

- con01 has 23Gi/18Gi available, swap 0B — different from idc03 pressure profile.
- idc03 uses `MemoryHigh=1200M MemoryMax=1600M OOMScoreAdjust=500`. Do **not** copy blindly; decide based on con01 workload profile.
- If applied, draft a con01-specific drop-in play with `--check --diff --limit con01`.

## 5. Rollback

```bash
# On con01, user scope (approval required before running)
systemctl --user disable --now jevos.service
rm -f ~/.config/systemd/user/jevos.service
systemctl --user daemon-reload
# Optional: remove bundle only with explicit approval
# rm -rf ~/jev-bench/jev
```

If using `--machine=tony@.host` pattern, include `become: true` as in idc03 playbook and record why.

## 6. Risks / notes

- **Large bundle (~755M observed on idc03):** transfer time and disk; verify checksums.
- **Provenance:** copying from idc03 is convenient but must be explicitly approved and hash-pinned; not an implicit trust upgrade.
- **User lingering:** idc03 had lingering enabled; verify on con01 before relying on user service persistence (`loginctl show-user tony -p Linger`).
- **Port exposure:** service should bind 127.0.0.1 only (verify after start; do not expose 8017 publicly).
- **No P0 run implied:** service healthy != P0 ready. Still need openrouter/provider decision (if glue requires), P0 CLI pin, replay dry check, quiet-host snapshot, explicit P0 run approval.

## 7. Recommended next action

1. Get explicit approval for **source of truth** (copy idc03 bundle vs approved release artifact) and record hash manifest.
2. I draft `p0-phase4b-jevos-service-con01.check.yml` (parameterized copy of jevos-service, `hosts: con01`, check-mode, no auto-start without approval) and, if approved, a bundle-sync draft.
3. Only after approval: run check-mode, review diff, then execute with explicit confirmation.