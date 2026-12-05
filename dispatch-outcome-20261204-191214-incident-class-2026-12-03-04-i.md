# Dispatch outcome — ansible-systemd-resource-governance (OPS-1726)

Card: `ansible-systemd-resource-governance` — incident class 2026-12-03/04:
idc03 CPU saturation starved mddb-ops writes; manual CPUWeight drop-ins
were host-local. This dispatch generalized them into declared,
SSOT-driven, converge-checked governance fleet-wide.

Branch: `dispatch/20261204-191214-incident-class-2026-12-03-04-i` (not pushed)

## What changed

- `docs/ssot/infrastructure/ssot.systemd-governance.yml` (new) — 5 service
  classes: interactive/datastore/gateway/inference at CPUWeight=IOWeight=1000,
  batch at 50. The idc03 lesson is structural: all service classes share
  weight 1000 so inference can never starve datastore/gateway; the whole
  ssot.jobs.yml job fleet sits at 50. Per-host unit maps seeded from live
  audit of idc03/idc02/con01/tony-omen/tony-dell/mn01/tony-macbook.
- `scripts/systemd-governance.py` (new) — renderer/validator; `--host`,
  `--all`, `--check`. `job_fleet: batch` derives every enabled
  dispatch:systemd job for the host from ssot.jobs.yml — new jobs get
  governance automatically.
- `ansible/playbooks/systemd-governance.yml` (new) — converges
  `~/.config/systemd/user/<unit>.service.d/99-cpu-{priority,deprioritize}.conf`
  (+ `/etc/systemd/system` for `system_units`, become). Apply-gated on
  `systemd_governance_apply`; census via `systemctl list-unit-files`
  (covers podman-quadlet generated units) with `check_mode: false`.
- `ansible/inventory/hosts.yml` — new `systemd_governed` group (7 hosts).
- `scripts/ops/converge-check.py` — 7 new CONVERGES pairs. Drop-in diffs
  trip the `.d/` MANUAL_PATTERNS flag → drift detected, auto-apply
  deliberately blocked for human review.
- `scripts/ci-standard.sh` — manifest `--check` gate.
- `docs/ssot/ssot.index.yml` — index entries (both sections).
- `docs/ssot/jobs/infrastructure/2026-12-04-systemd-resource-governance.yml`
  — full job record: audit data, per-host apply results, rollback, lessons.

## Applied + verified live (all 7 hosts, failed=0)

- idc03: 115 drop-ins; ollama/mddb-ops/chaba-board-api=1000,
  job-health-sweep=50. Post-apply `--check --diff`: changed=0 (5m05s,
  inside converge-check's 420s timeout).
- tony-dell: user mddb/gemini-ollama-proxy=1000 + SYSTEM ollama=1000
  (only system-scope entry; become path verified).
- tony-omen: 11 inference/datastore units=1000 + job fleet=50.
  `mddb.service` is not-found there — removed from declared units.
- idc02: ollama (podman-generated)=1000, mddb-ops=1000, caddy-edge=1000.
- con01: ollama/mddb-follower/caddy-edge=1000 (verified via dell jump).
- mn01: 7 job units=50. Drift proof: tampered drop-in → --check --diff
  showed exact diff; restored → changed=0.
- tony-macbook: 4 job units=50.

MemoryMax/MemoryHigh deliberately NOT managed — owned by existing
60-idc03-memory.conf / user.control / unit-file mechanisms.

## How to verify

```
python3 scripts/systemd-governance.py --check          # manifest valid
# per host (controller tony-dell):
ansible-playbook -i inventory/hosts.yml playbooks/systemd-governance.yml \
  --limit <host> -e systemd_governance_apply=true --check --diff   # changed=0
ssh <host> 'systemctl --user show ollama.service -p CPUWeight --value'
```

Rollback: delete rendered `99-cpu-*.conf` files + `daemon-reload`; units
fall back to CPUWeight=100. No restarts triggered.

lessons:
- ansible `command`/`shell` tasks are skipped under --check — read-only
  censuses feeding --check --diff need `check_mode: false` or drift
  detection is vacuous (empty census → false clean).
- podman quadlets generate .service units under
  /run/user/*/systemd/generator/ — file-stat on ~/.config/systemd/user
  misses them; `systemctl list-unit-files` is the correct census.
- `systemctl set-property` writes to `~/.config/systemd/user.control/`,
  not `<unit>.service.d/` — audit both when codifying live weights.
- ansible set_fact stores empty lists as the string "[]" — `| length` is
  2 and map()/loop crashes; inline filter exprs or block-guard on raw.
- playbook_dir is ansible/playbooks — repo-root paths need ../../ not ../.
