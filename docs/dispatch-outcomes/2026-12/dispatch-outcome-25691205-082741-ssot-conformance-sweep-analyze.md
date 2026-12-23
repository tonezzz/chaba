# Dispatch outcome — ssot-conformance-sweep-analyze (2026-12-05)

## What was done

Audited all 5 assigned ansible playbooks against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`). For each: read the playbook + referenced
vars/tasks/inventory, cross-checked declarations, ran
`ansible-playbook --syntax-check` (all clean).

## Verdicts (docs/reports/conformance/verdicts/<slug>.json)

| Unit | Verdict | Notes |
|---|---|---|
| ada-ocb-upgrade.yml | conformant | Textbook prep-plan-apply-verify: gated approval, card_ref traceability, rollback pre-stated, reuses verify gate, registered in playbook_registry |
| ada-ocb-verify.yml | conformant | Read-only contract gate, canonical benchmark artifact contract, optional board notify |
| agent-runner.yml | **debt** | Silent no-op — see below |
| aihub-bridge.yml | conformant | Idempotent converge of declared tony-dell service (ssot.audit.hosts.yml), preflight + health check |
| audit-cloudflare-tokens.yml | conformant | Read-only, no_log, vault-sourced tokens, explicit host scope matching ssot.secrets.yml |

## Finding → card

`agent-runner.yml` targets `hosts: agent_runners` — a group that exists
nowhere in `ansible/inventory/` or SSOT (syntax-check warns "Could not
match supplied host pattern"). ~12 `runner_agent_*` vars it consumes are
also undefined repo-wide; it is absent from `playbook_registry` and
duplicates the canonical scheduled `deploy-runner-agent.yml`. Filed as
**OPS-1779** (`agent-runner-yml-is-a-silent-no-op-agent-b62e7b`) with
retire-vs-finish options.

## Harness gap (important for the parent card)

`scripts/ops/conformance-frontier.py` does **not exist** in this checkout —
the phase-1 engine card `conformance-sweep-ssot-vs-code-iterative-1af31c`
is still queued, yet the nightly sweep card was already generated
referencing it. The `record` step could not run. Workaround applied:
verdict JSONs written per the described schema and hand-recorded into
`docs/reports/conformance/frontier.json` (`{unit: {status, verdict,
verdict_ref, at}}` shape from the card spec, `_meta` flags it as
hand-recorded). When the frontier tool lands it should ingest or
regenerate this file. Worth a note on the parent card: sweep generation
should gate on the engine existing.

## Child units discovered (for future frontier seeding)

- ansible/playbooks/tasks/ada-ocb-probe.yml
- ansible/playbooks/tasks/ada-ocb-assert.yml
- ansible/playbooks/tasks/ada-ocb-edge-probe.yml
- ansible/playbooks/tasks/benchmark-report-write.yml
- ansible/playbooks/tasks/board-api-comment.yml
- ansible/playbooks/vars/ada-ocb-upgrade.yml

## How to verify

- `ls docs/reports/conformance/verdicts/` — 5 JSON verdicts
- `cat docs/reports/conformance/frontier.json` — recorded state
- `cd ansible && ansible-playbook playbooks/agent-runner.yml --syntax-check` → "Could not match supplied host pattern, ignoring: agent_runners"
- Card OPS-1779 on the board; final comms posted to conformance-sweep-20261205.

lessons:
- The nightly conformance-sweep card was generated before its engine (conformance-frontier.py) existed — generated sweep cards should check the tool is present before embedding `record` instructions, or the audit contract degrades gracefully (verdict JSONs + hand-written frontier.json worked fine).
- ansible `hosts:` patterns that match no inventory group fail SILENTLY (syntax-check only warns) — a playbook can look runnable and do nothing; grep the group name across inventory+SSOT before trusting a playbook.
- Playbooks merged from sibling checkouts (agent-runner.yml came from ada-ocb) can arrive without their inventory groups/vars files — conformance sweeps should check every `hosts:`/`vars` reference resolves in-repo.
