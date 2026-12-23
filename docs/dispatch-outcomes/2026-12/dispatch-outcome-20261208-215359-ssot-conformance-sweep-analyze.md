# Dispatch outcome — conformance-sweep-20261208 (SSOT-CONFORMANCE analyze)

## What was done

Audited the 5 assigned ansible playbook units against
`docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`,
`ssot.host-roles.yml`, `ssot.host-software.yml`. All playbooks
`yaml.safe_load`-clean; every referenced canonical source file
(`ansible/files/...`, `stacks/...`, `ansible/inventory/cloudflare/...`)
verified present. Cross-checked `scripts/ops/converge-check.py`
CONVERGES/DIGEST_ONLY registration, inventory groups, and
`ssot.audit.hosts.yml` expected-service declarations.

## Verdicts (all recorded via conformance-frontier.py, remote comms posted)

| unit | verdict | notes |
|---|---|---|
| ansible/playbooks/bench-edu-manage.yml | **debt** | `hosts: all` with no `ansible_limit` scope assert (target_policy: never blanket all:); absent from playbook_registry; hardcoded repo path. Card: BEN-2120 |
| ansible/playbooks/caddy-converge.yml | conformant | validate-before-reload, backup:true, DIGEST_ONLY registered for all 5 hosts, documented tony-dell exclusion. Children filed: caddy-mn01.service, idc02 web-srv Caddyfile |
| ansible/playbooks/cloudflare-dns-converge.yml | **debt** | exemplary gating (cf_dns_apply+card_id+check_mode, no deletes, post-apply assert) but NOT in converge-check CONVERGES → no scheduled DNS drift detection for the governed zone. Card: OPS-2121. Child: dns-records.surf-thailand.yml |
| ansible/playbooks/con01-base.yml | conformant | scope+apply gates, locked-password sudoers hard-gate, visudo validate, canonical DRIFT-AUDIT line, converge-check registered |
| ansible/playbooks/con01-jev-services.yml | conformant | copy+daemon-reload+enable (never restart), scope guard, converge-check + ssot.audit.hosts.yml declare-verify symmetry satisfied |

## Deliverables

- `docs/reports/conformance/verdicts/ansible-playbooks-{bench-edu-manage,caddy-converge,cloudflare-dns-converge,con01-base,con01-jev-services}-yml.json`
- Frontier state: `reports/conformance/frontier.json` (gitignored, per-checkout) — 5 verdicts applied; 3 children registered pending
- Kanban cards filed via board-api: `conformance-bench-edu-manage-scope-and-registry` (BEN-2120), `conformance-cloudflare-dns-converge-drift-detection` (OPS-2121)
- Card comms posted on `conformance-sweep-20261208`

## How to verify

- `python3 -c "import json;[print(json.load(open(f'docs/reports/conformance/verdicts/ansible-playbooks-{u}-yml.json'))['verdict']) for u in ['bench-edu-manage','caddy-converge','cloudflare-dns-converge','con01-base','con01-jev-services']]"`
- `python3 scripts/ops/conformance-frontier.py next 5` shows remaining pending units; the 5 audited units show scanned/debt
- Cards visible on the board under backlog

lessons:
- conformance-frontier `record` runs `sync()` first, which already applies locally-present verdict JSONs — a same-timestamp re-apply returns changed:false and skips save_frontier; run `next 1` afterwards to persist the merged state.
- The durable frontier is `reports/conformance/frontier.json` (gitignored); `docs/reports/conformance/frontier.json` is a legacy hand-recorded file from before the engine existed — do not confuse them.
- Verdict children inside the JSON file are honored by sync; `--child` CLI args are only needed when recording without a verdict file.
- Debt precedent: playbook_registry omission alone was judged debt for ada-ocb companions (conformance-ocb-playbook-registry-gap); applied the same standard to bench-edu-manage, but treated converge-check-registered playbooks' registry absence as a minor note since converge-check is the operative discovery path for converges.
