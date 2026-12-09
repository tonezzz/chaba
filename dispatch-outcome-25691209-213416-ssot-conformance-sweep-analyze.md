# Dispatch outcome — SSOT-CONFORMANCE sweep (card conformance-sweep-20261209)

## What was done

Audited all 5 assigned ansible units against
`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml` (+ `ssot.routes.yml`, `ssot.audit.hosts.yml`,
`ssot.services.yml`, `caddy-converge.yml` as needed for cross-checks).
Wrote one verdict JSON per unit under
`docs/reports/conformance/verdicts/`, recorded each via
`scripts/ops/conformance-frontier.py record` (remote comms posted to the
`conformance-frontier` card), and filed kanban cards for every
drift/debt verdict.

## Verdicts

| Unit | Verdict | Finding |
|---|---|---|
| ansible/files/idc02/web-srv/Caddyfile | **debt** | Header claims GENERATED from ssot.routes.yml + render-routes.py, but no script emits this path (render-routes.py writes stacks/web/Caddyfile.generated). Hand-maintained file wearing a generated banner — routes.yml edits never reach this origin. → card OPS-2144 |
| ansible/files/mn01/systemd/caddy-mn01.service | **conformant** | Correct user-unit shape; declared in ssot.audit.hosts.yml expected_services + ssot.services.yml; deployed by caddy-converge.yml with validate/restart/probe. |
| ansible/inventory/cloudflare/dns-records.surf-thailand.yml | **conformant** | YAML valid; consumed by registered playbook cloudflare-dns-converge.yml (report-only default, gated apply, never deletes); A-record IPs match live fleet; retirement candidates annotated. |
| ansible/playbooks/container-quadlet-converge.yml | **debt** | stacks/ single-canonical + spec_only_dirs verified accurate for all 6 hosts; BUT basename collision on idc03: flat stacks/idc03/{chaba-postgres,chaba-redis}.container collide with <svc>/ dir copies on the same dest — copy-loop order picks the winner (comment-only diff today). → card OPS-2145 |
| ansible/playbooks/converge-ocb-services.yml | **drift** | Template ansible/playbooks/templates/ocb-converge.sh.j2 does not exist — playbook fails at the render task on master since introduction (pre-existing, documented in docs/ssot/jobs/infrastructure/2026-12-05-ansible-ssot-parity.yml) yet still advertised in playbook_registry. → card OPS-2146; child unit ansible/playbooks/templates/ocb-converge.sh.j2 recorded pending |

## Cards filed

- OPS-2144 conformance-idc02-web-srv-caddyfile-wear-5997c2 (backlog)
- OPS-2145 conformance-quadlet-converge-basename-co-7eb544 (backlog)
- OPS-2146 conformance-converge-ocb-services-yml-br-306a05 (backlog, high — dead registered door)

## How to verify

- `ls docs/reports/conformance/verdicts/ansible-*` — 5 new verdict files (committed e25aae61d65 on dispatch branch).
- `python3 scripts/ops/conformance-frontier.py next 5` — these units no longer pending.
- Reproduce drift: `find ansible -name 'ocb-converge.sh.j2'` → nothing; `grep -n CADDY_OUT scripts/render-routes.py` → stacks/web/Caddyfile.generated only.

lessons:
- The conformance "unit" set includes ansible/files payloads — check BOTH the file's own claims (e.g. GENERATED banners) and its deploy path before verdicting; a generated banner with no emitter is debt, not conformant.
- stacks/<host>/ holds both flat *.container files and <svc>/ dirs; the quadlet converge flattens by basename so flat+dir duplicates silently collide — always enumerate real quadlet files per host when auditing that playbook.
- converge-ocb-services.yml's missing template was already documented in a job SSOT but had no dedicated card — "documented in a job file" is not the same as "tracked work"; the sweep card filing closed that gap.
