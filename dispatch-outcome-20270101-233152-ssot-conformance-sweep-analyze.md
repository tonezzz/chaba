# Dispatch outcome — ssot-conformance-sweep-analyze (conformance-sweep-20261231)

## What was done

Audited all 5 assigned ansible playbooks against
`docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`,
`ssot.host-roles.yml`, `ssot.host-software.yml` (+ cross-checked
`ssot.audit.hosts.yml`, `ssot.security.*.yml`, `ssot.host-tools.yml`,
`ssot.devnest-lanes.yml`, inventory groups/host_vars, converge-check /
converge-census consumers).

| unit | verdict | headline |
|---|---|---|
| ansible/playbooks/chrome-memory-saver.yml | **drift** | ungated mutation — no `*_apply`/`*_approved` var, no card_id/card_ref assert |
| ansible/playbooks/deploy-agy-cli.yml | **drift** | scope `all:!disabled:!macos:!phones` installs agy on idc03 (no AGY_LANES) + idc02 assert-fails every run; no agy_hosts group; ungated |
| ansible/playbooks/devin-desktop-health.yml | **drift** | assess path verified read-only (converge_census CHECK_BYPASS_VERIFIED), but gated `health_apply` fix lacks card_id/card_ref assert |
| ansible/playbooks/iperf3-lan-ufw.yml | **drift** | gated apply + --limit assert present, but no card_id/card_ref assert (var_contract.gated_apply) |
| ansible/playbooks/mn01-bitnet-server.yml | **conformant** | textbook: read-only default, scope+card asserts, declared in ssot.audit.hosts.yml, rollback + consumer proof |

## Verification performed

- `yaml.safe_load` on all 5 playbooks — OK.
- `ansible-playbook --syntax-check --check` on all 5 — rc=0 for 4;
  iperf3-lan-ufw rc=4 on tony-omen ONLY because the community.general
  collection is not installed on this host (pinned 14.0.1 in
  ansible/requirements.yml; canonical controller tony-dell has it).
  Module name `community.general.ufw` verified correct — env limitation,
  not playbook drift.
- Template/helper artifacts verified present:
  `ansible/playbooks/templates/chrome-mem-saver.json.j2`,
  `ansible/files/devin-chat-defaults-pin.py`,
  `ansible/files/mn01/user-units/bitnet-server.service`.
- Declare-verify symmetry checked per unit: bitnet-server declared in
  ssot.audit.hosts.yml mn01 expected_services; iperf3 5201/tcp rule
  declared in ssot.security.{tony-dell,mn01,tony-omen}.yml + tool in
  ssot.host-tools.yml; devin_desktop_hosts group mirrors the
  devin_desktop capability in ssot.host-software.yml.

## Deliverables

- 5 verdict JSONs: `docs/reports/conformance/verdicts/ansible-playbooks-<unit>-yml.json`
- All 5 recorded via `scripts/ops/conformance-frontier.py record`
  (frontier.json shows status drift×4 / scanned×1, verdict_ref → full
  files; `cv|` comms posted to the `conformance-frontier` card).
- 3 drift cards filed via board-api POST /card (auto-armed queued):
  - `conformance-chrome-memory-saver-ungated-apply` (MEM-4000)
  - `conformance-deploy-agy-cli-scope-gate` (DEV-4001)
  - `conformance-gated-apply-card-asserts` (KNB-4002 — covers
    devin-desktop-health + iperf3-lan-ufw, identical fix class)

## How to verify

- `python3 -c "import json; [json.load(open(f'docs/reports/conformance/verdicts/ansible-playbooks-{u}-yml.json')) for u in ['chrome-memory-saver','deploy-agy-cli','devin-desktop-health','iperf3-lan-ufw','mn01-bitnet-server']]"`
- `python3 -c "import json; f=json.load(open('reports/conformance/frontier.json')); [print(u, f['units'][u]['status'], f['units'][u]['verdict_ref']) for u in f['units'] if 'chrome-memory-saver' in u or 'deploy-agy-cli' in u or 'devin-desktop-health' in u or 'iperf3' in u or 'bitnet' in u]"` (frontier.json is gitignored/local — on the served checkout use `conformance-frontier.py sync`)
- Cards: `GET /apps/board-api/card?id=<id>` or the board UI; comms `cv|` on card `conformance-frontier`.

spec_coverage:
  - item: "For EACH of the 5 units: read code, load mapped SSOT rubrics, verify (py_compile/syntax/tests/ssot-validate)"
    status: done
    note: "All 5 playbooks read in full; all 3 rubric SSOTs read; yaml.safe_load + ansible-playbook --syntax-check --check run (iperf3 blocked locally by missing community.general collection — documented, env-only)."
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py record --actor devin"
    status: done
    note: "5 verdict files written + validated; record ran for all 5 (changed=true, remote=posted); frontier.json verdict_ref verified."
  - item: "drift/debt verdicts MUST file a kanban card via POST /card"
    status: done
    note: "4 drift verdicts -> 3 cards (MEM-4000, DEV-4001, KNB-4002); mn01-bitnet conformant needs none."
  - item: "Reusable knowledge -> POST /lesson or MDDB chaba-lessons"
    status: done
    note: "No new reusable knowledge beyond the verdict files themselves; the recurring gated-apply-assert fix class is already codified in ssot.ansible-change-procedure.yml var_contract and prior conformance cards."

lessons:
  - conformance-frontier.py record prints `verdict_file: null` even when --verdict-file was passed and the file pre-exists — verify via frontier.json `verdict_ref`, not the printed field (known pitfall, reconfirmed).
  - ansible-playbook --syntax-check needs ANSIBLE_VAULT_PASSWORD_FILE override on hosts without ~/.config/secrets/ansible-vault-password, AND fails module-resolution for collections not installed locally (community.general on tony-omen) — env gaps, not playbook drift; canonical controller is tony-dell.
  - dispatch-guard blocks bare `ansible-playbook`; `--syntax-check --check` passes the guard and is sufficient for syntax verification.
  - The gated_apply var_contract (card_id/card_ref assert, check_mode-exempt) is now the established conformance bar — 4 of 5 playbooks in this batch predate or miss it; expect more of the same defect class in remaining ansible/playbooks units.
