# Dispatch outcome — conformance-sweep-20261214 (attempt 2)

## What was done

Audited all 5 assigned ansible playbooks against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`). Prior attempt failed on a provider rate-limit
(exit=1 before any work); this run completed the full contract.

Verification per unit: full read, `ansible-playbook --syntax-check`
(all 5 clean), `yaml.safe_load` (all OK), inventory group resolution,
cross-checks against `scripts/ops/converge-check.py` (CONVERGES +
DIGEST_ONLY registration), `config-drift-audit.py` wiring,
`ssot.jobs.yml` / `ssot.audit.hosts.yml` declarations, and the
`fleet-restic` role source.

## Verdicts (recorded via conformance-frontier.py, remote posted)

| unit | verdict | note |
|---|---|---|
| ansible/playbooks/emergency-watchdog.yml | **debt** | playbook deploys emergency-watchdog.service/.timer user units on 7 hosts but they are undeclared in ssot.jobs.yml, ssot.audit.hosts.yml, ssot.systemd-governance.yml (grep-verified 0 hits) — declare-verify symmetry gap; drift detection only via converge-check --check |
| ansible/playbooks/env-key-set.yml | conformant | strictest apply gate in fleet (apply+card_id+--limit), no_log secrets handling, registered in playbook_registry |
| ansible/playbooks/fleet-health.yml | conformant | read-only audit feed wired into config-drift-audit.py for all 7 hosts; zram exceptions declared in host_vars |
| ansible/playbooks/fleet-repo-sync.yml | conformant | no apply gate but mutation is git-safe-pull.sh (designed-safe, non-destructive); --check is real read-only; serial:1 + any_errors_fatal:false |
| ansible/playbooks/fleet-restic.yml | conformant | apply+--limit gate, role never templates RESTIC_PASSWORD, units declared in ssot.jobs.yml + audit.hosts, converge-check registered |

## Card filed

- **OPS-2491** `declare-emergency-watchdog-user-units-in-a3363d` (backlog,
  low) — declare the watchdog units in expected-state SSOT or document
  the converge-check-only coverage decision.

## Deliverables

- `docs/reports/conformance/verdicts/ansible-playbooks-{emergency-watchdog,env-key-set,fleet-health,fleet-repo-sync,fleet-restic}-yml.json`
- frontier.json entries + `cv|` comms on card `conformance-frontier`
- card comms on `conformance-sweep-20261214`

## How to verify

```
python3 -c "import json; [print(json.load(open(f'docs/reports/conformance/verdicts/ansible-playbooks-{u}-yml.json'))['verdict']) for u in ['emergency-watchdog','env-key-set','fleet-health','fleet-repo-sync','fleet-restic']]"
grep -rn emergency-watchdog docs/ssot/infrastructure/ssot.jobs.yml docs/ssot/infrastructure/ssot.audit.hosts.yml   # -> 0 hits (the debt)
```

lessons:
- conformance verdicts for playbooks should grep the DECLARING SSOTs (ssot.jobs.yml, ssot.audit.hosts.yml expected_services, ssot.systemd-governance.yml) for units the playbook installs — converge-check --check coverage alone does not satisfy declare-verify symmetry.
- `ansible-playbook --syntax-check` works fine from a dispatch worktree (ansible core 2.22 on PATH) — cheap real verification for *.yml units.
- fleet-repo-sync.yml has no apply gate by design (the converge IS git-safe-pull.sh); "no *_apply var" alone is not drift when the delegated script is the safe door — check what the playbook actually invokes before flagging.
