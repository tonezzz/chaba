# Dispatch outcome — conformance-sweep-20261215 (SSOT-CONFORMANCE sweep, analyze)

## What was done

Audited all 5 assigned ansible playbook units against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`, plus `ssot.jobs.yml`/`ssot.hardware.yml` where the
unit declares state). For each unit: read the playbook, loaded the rubric
files, verified YAML parse (`yaml.safe_load`), verified every referenced
script/template/vars file exists on disk, and checked declare-verify symmetry
(job SSOT entries, inventory groups, host-role scoping).

## Verdicts — all 5 CONFORMANT (no drift/debt, no new cards required)

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/fs-catalog.yml | conformant | Declared weekly job in ssot.jobs.yml (idc02, Sun 07:15); read-only collector + controller consolidation; --check contract correct |
| ansible/playbooks/gemini-context-cache-proof.yml | conformant | Enforces --limit assert, no_log key handling + key-shape redaction, 402/401 preflight; not in playbook_registry (acceptable — curated, one-off diagnostic) |
| ansible/playbooks/ha-dashboard-deploy.yml | conformant | Probe->backup->promote->verify chain; token via 0600 file + no_log; check-mode never touches live HA. Minor: no ansible_limit assert and no *_approved var, but every task is gated to tony-omen so a bare run is self-limiting |
| ansible/playbooks/harden-secret-files.yml | conformant | Exemplar gated apply: approval flag, empty default map, stat guards (exists/isreg/owner), mode-only chmod, post-verify + rollback note |
| ansible/playbooks/hardware-census.yml | conformant | Read-only probe, become scoped to probe only, canonical reports/ansible-benchmark artifacts + tony-dell trend feed; declared in ssot.hardware.yml. Weekly schedule still backlog card hardware-census-weekly (OPS-2095) — tracked debt, not playbook drift |

## Deliverables

- Verdict JSONs: `docs/reports/conformance/verdicts/ansible-playbooks-{fs-catalog,gemini-context-cache-proof,ha-dashboard-deploy,harden-secret-files,hardware-census}-yml.json`
- Frontier state: all 5 units recorded `scanned`/`conformant` via
  `scripts/ops/conformance-frontier.py record` (remote `cv|` comms posted to
  the `conformance-frontier` card).
- Card comms posted on `conformance-sweep-20261215`.

## How to verify

```
python3 -c "import json; d=json.load(open('reports/conformance/frontier.json')); print({k:v['status'] for k,v in d['units'].items() if 'ansible/playbooks' in k})"
ls docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json
```

## Notes / risks

- No drift or debt verdicts → no kanban cards filed (contract requires cards
  only for drift/debt). The one real gap found — hardware-census has no
  weekly timer — is already tracked by card `hardware-census-weekly`.
- ansible-playbook/ansible-lint not installed on this host; verification was
  YAML parse + static read + SSOT cross-reference, which is the appropriate
  depth for read-only/gated playbooks that cannot be safely executed here.

lessons:
- conformance-frontier.py `record --verdict-file <path>` treats an existing file as "agent already wrote it" — output shows verdict_file:null but the frontier entry + remote cv| comm still post correctly; verify via reports/conformance/frontier.json units map.
- ansible playbook conformance: check BOTH the declaring SSOT (ssot.jobs.yml for scheduled jobs, ssot.hardware.yml/ssot.home-assistant.dashboards.yml for declared surfaces) AND that every file path the playbook references (scripts, templates, vars, snapshot JSONs) actually exists in the worktree.
- `hosts: all` playbooks can still conform to the --limit target policy when they carry an explicit ansible_limit assert (gemini-context-cache-proof pattern) or when every task is host-gated (ha-dashboard-deploy tony-omen pattern).
