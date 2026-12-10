# Dispatch outcome — conformance-sweep-20261210 (SSOT conformance sweep, 5 ansible units)

## What was done

Audited 5 ansible playbooks against the mapped SSOT rubrics
(ssot.ansible-change-procedure.yml, ssot.host-roles.yml,
ssot.host-software.yml), wrote verdict JSONs, and recorded all five via
`scripts/ops/conformance-frontier.py record` (remote cv| comms posted to the
`conformance-frontier` card).

| unit | verdict | evidence highlights |
|---|---|---|
| ansible/playbooks/deploy-con01-ada-warm-standby.yml | conformant | con01 DR role + masked-inactive units declared in ssot.audit.hosts.yml; repo-canonical .standby payloads exist; single-host assert; check-mode honest |
| ansible/playbooks/deploy-devin-desktop-gpu-off.yml | **debt** | `--check --diff` is NOT read-only: `ansible.builtin.script` ignores check mode and devin-argv-pin.py has no apply/dry-run switch, so the documented preflight writes ~/.devin/argv.json. Filed card DEV-2176 (conformance-devin-desktop-gpu-off-check-mode) |
| ansible/playbooks/deploy-devin-dispatch-watch.yml | conformant | manifest sha256 pin verified live (364aaa03… == file); backup+assert; oneshot-timer no-handler rationale correct |
| ansible/playbooks/deploy-devin-dispatch.yml | conformant | manifest sha256 pin verified live (7a288223… == file); same pinned-converge pattern |
| ansible/playbooks/deploy-devin-mcp-config.yml | conformant | registered in playbook_registry; hosts == ssot.mcp.yml agent_lane_hosts [tony_omen,tony_dell]; converge-check.py wired; exemplary secret hygiene (b64 env staging, placeholder guard, backup before apply) |

## Deliverables

- `docs/reports/conformance/verdicts/ansible-playbooks-deploy-{con01-ada-warm-standby,devin-desktop-gpu-off,devin-dispatch-watch,devin-dispatch,devin-mcp-config}-yml.json`
- Frontier state recorded for all 5 units (status: 4 scanned, 1 debt)
- Card `conformance-devin-desktop-gpu-off-check-mode` (ref DEV-2176) filed in backlog for the check-mode debt
- Progress + final comms posted to `conformance-sweep-20261210`

## How to verify

- `python3 scripts/ops/conformance-frontier.py next 5` — the 5 units should no longer appear as pending
- `cat docs/reports/conformance/verdicts/ansible-playbooks-deploy-devin-desktop-gpu-off-yml.json`
- Board: card DEV-2176 in backlog; cv| comms on `conformance-frontier`

lessons:
- `ansible.builtin.script` does not support check mode — a playbook that documents `--check --diff` as a read-only preflight but runs a mutating script under it silently converges during "plan". Repo convention is `check_mode: false` + an apply flag derived from `ansible_check_mode` (prune-worktrees.yml PRUNE_APPLY pattern).
- Manifest-pinned tool playbooks (deploy-devin-dispatch*.yml) are cheap to fully verify: sha256 the source file and compare to `scripts/devin/runner-tooling.manifest.json` — both pins matched live.
- con01 warm-standby playbook is the exemplar for inert-unit installs: non-systemd `.standby` suffix payloads + canonical names masked to /dev/null + stat-guard refusing to mask over a real unit + expected_state: inactive declarations in ssot.audit.hosts.yml.
