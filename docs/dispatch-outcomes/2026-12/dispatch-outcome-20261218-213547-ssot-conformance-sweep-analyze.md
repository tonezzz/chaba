# Dispatch outcome — conformance-sweep-20261218 (SSOT conformance, 5 ansible playbooks)

## What was done

Analyzed all 5 assigned units against their mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`), cross-checked against
`ssot.audit.hosts.yml`, `ssot.jobs.yml`, `converge-check.py`, and the
referenced payload files under `ansible/files/` + `stacks/`.

Verification performed per unit: full read, `yaml.safe_load`, and
`ansible-playbook --syntax-check` under ansible-core 2.21.7 (installed
into a throwaway `/tmp` venv via `uv` — the real inventory needs a vault
password file absent on this host, so syntax checks ran against a
minimal temp inventory; import_playbook var-override semantics were
proven with a live two-playbook test).

## Verdicts (all recorded via conformance-frontier.py + remote cv| comms)

| unit | verdict | ref |
|---|---|---|
| ansible/playbooks/deploy-doc-archive.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-deploy-doc-archive-yml.json |
| ansible/playbooks/host-preboot.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-host-preboot-yml.json |
| ansible/playbooks/host-reboot.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-host-reboot-yml.json |
| ansible/playbooks/idc02-base.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-idc02-base-yml.json |
| ansible/playbooks/idc02-jev-services.yml | **drift** | docs/reports/conformance/verdicts/ansible-playbooks-idc02-jev-services-yml.json |

## The one drift finding (real work → carded)

`idc02-jev-services.yml` `jev_unit_enable` still lists `jevos.service`.
`ssot.audit.hosts.yml` (idc02 section) declares jevos.service
`expected_state: inactive` — "RETIRED to warm standby 2026-12-06
(card jevos-consumer-flip-idc03 / OPS-1827)", rollback = manual
`systemctl --user enable --now`. The playbook's last commit (ddcbbec,
2026-12-05) predates that retirement by one day; it correctly excluded
`open-jev.service` for the same reason but was never updated for
jevos. A gated apply would silently re-arm the declared rollback while
the audit stays green (enable ≠ start). Carded as **OPS-1711**
(`conformance-idc02-jev-services-jevos-enable-drift`, dispatch/free_lane).

## Deliverables / how to verify

- 5 verdict JSONs committed on `dispatch/20261218-213547-ssot-conformance-sweep-analyze`
  (commit d0158f79db4).
- Frontier state: `docs/reports/conformance/frontier.json` shows all 5
  units scanned/drift; `cv|<unit>|<verdict>|<ref>` comms posted to the
  `conformance-frontier` card.
- Card comms posted to `conformance-sweep-20261218`.
- Verify: `python3 -c "import json;[print(json.load(open('docs/reports/conformance/verdicts/'+f))) for f in [...]]"` or read the files directly.

## Notes

- `conformance-frontier.py record` prints `changed:false,
  verdict_file:null` when the agent pre-writes verdict files — sync()
  picks them up before the explicit apply, so local frontier.json was
  never persisted (save only fires on change). Re-ran sync+save manually;
  remote comms were unaffected. Frontier.json is gitignored anyway.
- ansible is not installed on this host and the fleet inventory needs a
  vault password (`~/.config/secrets/ansible-vault-password`, absent) —
  syntax checks used a temp inventory; sufficient for YAML/task-syntax
  validation but not module-resolution against real host_vars.

lessons:
- conformance-frontier.py `record` does not persist frontier.json when verdict files are pre-written (sync applies them first, changed=false → no save); run a manual load_frontier+sync+save_frontier afterwards if local state matters.
- Fleet ansible syntax-check on non-controller hosts: real inventory fails on missing vault password; use a minimal temp inventory + /tmp venv ansible-core — import_playbook vars precedence can be proven with a 2-file live test.
- Playbook enable-lists drift silently behind SSOT retirements: check every `*_unit_enable`/`enable` list against ssot.audit.hosts.yml expected_state before judging a converge playbook conformant.
