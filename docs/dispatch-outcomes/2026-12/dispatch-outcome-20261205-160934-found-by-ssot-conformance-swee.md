# Dispatch outcome — agent-runner.yml silent no-op (card agent-runner-yml-is-a-silent-no-op-agent-b62e7b)

## Decision

**Option A — retire.** `ansible/playbooks/agent-runner.yml` deleted. Rationale:
the card's verdict confirmed it is a silent no-op (`hosts: agent_runners`
matches nothing; ~12 `runner_agent_*` vars undefined; unregistered in
playbook_registry) and duplicates the canonical, scheduled,
checksum-gated `deploy-runner-agent.yml`. Critically, this exact playbook's
untracked ada-ocb twin already caused the 2026-11-26 fleet-wide runner-agent
drift incident (stale install overwrote the pinned one on all 7 Linux hosts;
216/GROUP unit failure) — finishing it as a second converge path would
recreate that drift-fight condition.

## Changes (commit acb5e2a792b on dispatch/20261205-160934-found-by-ssot-conformance-swee)

- `ansible/playbooks/agent-runner.yml` — deleted.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — two `runner-agent.timer`
  owner notes (tony-dell + con01 sections) repointed from
  `agent-runner.yml + deploy-runner-agent.yml` to `deploy-runner-agent.yml`
  only, with a retirement note citing this card.
- `docs/ssot/jobs/infrastructure/2026-12-05-agent-runner-playbook-retire.yml`
  — new job record: finding, decision rationale, procedure, verification,
  and a note that any future opt-in converge must be a NEW playbook with a
  declared group, not a resurrection of this file.

## Deliberately untouched

- `playbook_registry` in `ssot.ansible-change-procedure.yml` — agent-runner.yml
  was never registered; deploy-runner-agent.yml remains the sole entry.
- `preflight.yml` `runner_pilot` profile — generic, also used by
  aihub-bridge.yml.
- Historical records: conformance verdict JSON, `frontier.json`, dated job
  files, kanban card comms — left as the audit trail.

## Verification

- `grep -rn 'agent_runners' ansible/` — no matches (file deleted).
- `grep -rn 'agent-runner.yml' docs/ssot/infrastructure/` — only the two
  retirement notes citing this card.
- Both edited YAML files parse (`yaml.safe_load` OK).
- Canonical path unaffected: `runner-agent-converge.timer` on tony-dell still
  invokes `deploy-runner-agent.yml` nightly.

lessons:
- A playbook whose `hosts:` group doesn't exist fails silently — ansible only warns at --syntax-check; always grep the group name across inventory+group_vars+SSOT before trusting a playbook.
- When a card offers "finish vs retire" on infra that already caused an incident, the incident history is the decision input — don't create a second converge path for the same artifact.
- Dated job records and conformance verdicts are audit trail — update live SSOT owner notes, don't rewrite history.
