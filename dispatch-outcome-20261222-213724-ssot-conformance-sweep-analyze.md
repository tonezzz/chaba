# Dispatch outcome — conformance-sweep-20261222 (SSOT conformance sweep, analyze contract)

## What was done

Audited all 5 assigned ansible playbooks against the mapped SSOT rubrics
(docs/ssot/infrastructure/ssot.ansible-change-procedure.yml,
ssot.host-roles.yml, ssot.host-software.yml). For each: read the unit,
checked referenced assets/templates/vars exist, YAML-parsed, cross-checked
host scope vs inventory + host-roles, and calibrated verdict strictness
against prior verdicts in docs/reports/conformance/verdicts/.

## Verdicts (all recorded via conformance-frontier.py record --actor devin)

| unit | verdict | verdict file |
|---|---|---|
| ansible/playbooks/chrome-remote-desktop-session-type.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-chrome-remote-desktop-session-type-yml.json |
| ansible/playbooks/converge-fleet-services.yml | **drift** | docs/reports/conformance/verdicts/ansible-playbooks-converge-fleet-services-yml.json |
| ansible/playbooks/kk-external-backup.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-kk-external-backup-yml.json |
| ansible/playbooks/lane-cost-guard.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-lane-cost-guard-yml.json |
| ansible/playbooks/lib-bench.yml | **debt** | docs/reports/conformance/verdicts/ansible-playbooks-lib-bench-yml.json |

## Findings

- **converge-fleet-services.yml is broken two ways** (drift): the
  `fleet-converge.sh.j2` template was never committed (commit 8b8eb15
  admits it "builds on uncommitted fleet-converge work"), and the
  `mcp_health_*`/`chaba_db_*` vars were dropped when group_vars
  `all.yml -> all/main.yml` moved (ef335305c99). The play fails at the
  template task on every run. converge-ocb-services.yml is the maintained
  port. Card filed: **OPS-3078** (spec_verified stamped).
- **lib-bench.yml default run is not read-only** (debt): the dir-create and
  asset-staging tasks lack the `lib_bench_apply` gate the header promises;
  plus controller-side `lookup('env','HOME')` is used inside a remote-side
  command. Card filed: **BEN-3079** (spec_verified stamped).
- chrome-remote-desktop-session-type.yml: completed one-shot remediation,
  idempotent, card-referenced — conformant with minor notes (no apply
  gate, unregistered — both acceptable for this class).
- kk-external-backup.yml: exemplary scoping (assert --limit, apply gate,
  read-only preflight, declared timer in ssot.audit.hosts.yml) — conformant.
- lane-cost-guard.yml: mutations only via board-api /card-set (sanctioned
  door), verify stage re-fetches the board, artifacts match the
  ansible-benchmark contract — conformant with minor notes (mirrored
  routing tables can drift; cost_apply doesn't assert card_id).

## Frontier state

All 5 units recorded in reports/conformance/frontier.json (gitignored,
per-checkout) and `cv|` comms posted to the `conformance-frontier` card.
The drift verdict's `--child ansible/playbooks/templates/fleet-converge.sh.j2`
was recorded once as a pending unit (I initially passed --child on all 5
record calls; stray children on the 4 conformant/debt local entries were
cleaned from frontier.json — the committed verdict JSONs are correct, and
remote comms carry no children, so cross-host sync converges correctly).

## Verification

- `python3 -c "yaml.safe_load(...)"` on all 5 playbooks: OK.
- Template absence proven via `find ansible -name '*.j2'` + `git log --all`.
- Var absence proven via repo-wide grep + `git show` of both relevant commits.
- `ansible-playbook --syntax-check` could not run on this host (no
  ~/.config/secrets/ansible-vault-password — controller is tony-dell per
  SSOT); noted in each verdict's evidence field.
- Cards OPS-3078 / BEN-3079 created via POST /card with full specs.

spec_coverage:
  - item: "For EACH of the 5 listed units: read code, load mapped SSOT rubric files, verify where applicable, write verdict JSON to docs/reports/conformance/verdicts/<slug>.json"
    status: done
    note: "5 verdict JSONs written under docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json"
  - item: "record each verdict via conformance-frontier.py record <unit> --verdict --ref --actor devin"
    status: done
    note: "all 5 recorded; frontier.json shows scanned/drift/debt; cv| comms posted"
  - item: "drift/debt verdicts MUST file a kanban card via POST /card"
    status: done
    note: "OPS-3078 (drift: converge-fleet-services) + BEN-3079 (debt: lib-bench), both spec'd and spec_verified-stamped"
  - item: "post progress + final comms to card conformance-sweep-20261222"
    status: done
    note: "progress comment posted mid-run; final summary posted at end"

lessons:
  - conformance-frontier.py `record --child` applies to whichever unit is being recorded — pass it only on the verdict that discovered the child, not batch-wide.
  - ansible group_vars file->dir moves (all.yml -> all/main.yml) silently drop vars appended to the old file — grep group_vars/all/main.yml after such moves; two playbooks' vars were lost this way.
  - Playbooks 'building on uncommitted work' (commit-msg admission) merge as broken units — check template/file deps exist repo-wide, not just referenced.
  - ansible-playbook --syntax-check needs the vault password file (~/.config/secrets/ansible-vault-password) which only exists on the tony-dell controller — dispatch hosts can't syntax-check inventory-using playbooks.
