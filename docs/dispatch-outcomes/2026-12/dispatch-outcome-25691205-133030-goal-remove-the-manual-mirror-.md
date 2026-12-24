# Dispatch outcome — ansible-ssot-parity-loader-gates

## What changed

**Phase 1 — parity gate (new, read-only):**
`scripts/ansible/ssot-inventory-parity.py` asserts (a) every non-disabled
inventory host resolves to a `hosts:` block in `ssot.audit.hosts.yml` via
the canonical key map (+ host-roles keys stay inside the inventory),
(b) every non-retired audit host appears in inventory (exemption:
`michael-ha`, HAOS/not ansible-managed; `idc01` skipped via
`retired: true`), (c) every `*_key_map` value in group_vars/playbooks
resolves to a real key in its bound SSOT file. Per-subject verdicts,
exit 1 on FAIL. **Phase 3 purpose-group checks are in the same script**
(WARN-only by default; `--strict-purpose` promotes): opencode/devin_cli
capabilities vs `ssot.host-software.yml`, devin_desktop vs
ubuntu_desktops mirror, openchamber/restic_backup vs audit
expected_services, systemd_governed/sshd_managed/ollama_*/wifi_clients
vs their SSOT declarations. Wired as phase-0 of
`scripts/ops/ansible-audit-board.sh` (canonical daily audit lane,
idc02 job `ansible-audit-board`) — nonzero rc fails the unit without
skipping the playbook audits. Currently **41 ok / 0 warn / 0 fail, rc=0**.

**Phase 2 — shared loader + canonical maps:**
`ssot_key_map` (`tony-macbook→macbook`, → ssot.audit.hosts.yml) and
`sw_key_map` (`tony-macbook→kk-macbook`, → ssot.host-software.yml) moved
to `ansible/inventory/group_vars/all.yml` — one canonical place per SSOT
file. New `ansible/playbooks/tasks/ssot-host-context.yml` include_tasks
loads one SSOT doc via file-lookup+from_yaml and sets
`host_ssot_doc`/`host_ssot_key`/`host_ssot`. All six playbooks migrated
(local map copies deleted; converge-ocb-services + verify-host-software
use the include; four audit playbooks + disk-headroom consume the
group_vars map directly). `host-software-verify.j2` prefers the new
facts with map fallback; other templates unchanged.

## Verification

- `pytest tests/test_ssot_inventory_parity.py` — 2 passed (repo gate +
  synthetic inventory parser test).
- `ansible-playbook --check --diff --limit tony-dell`, 0 failed:
  verify-host-software (6/6 caps pass), audit-log-shipper,
  audit-worktrees, disk-headroom, audit-fleet-services (after one
  probe-only run seeded `reports/` — pre-existing fresh-checkout quirk).
- converge-ocb-services: shared loader verified end-to-end; the play
  then fails on `ocb-converge.sh.j2` which **does not exist on master
either** — pre-existing breakage, itemized in evidence.

## Findings (report-only, in evidence)

- converge-ocb-services.yml template missing on master — candidate card.
- audit-fleet-services `--check` needs pre-existing `reports/` dir —
  pre-existing ordering quirk.
- Purpose-group membership is fully consistent with SSOT today.

Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-ansible-ssot-parity.yml`.
Commit `2520d39` on `dispatch/25691205-133030-goal-remove-the-manual-mirror-`
(not pushed). Card comms posted.

lessons:
- ansible/inventory/hosts.yml declares purpose groups INLINE under all.children — fold them into the group table when parsing or checks see empty sets.
- audit playbooks' --check --diff on a fresh worktree fails on missing reports/ansible-benchmark/* artifacts — seed with one real probe-only run first.
- converge-ocb-services.yml has been broken on master since introduction — ocb-converge.sh.j2 was never committed.
