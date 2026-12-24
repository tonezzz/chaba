# Dispatch outcome — audit-managed-coverage-verify (AUD-1831)

## What changed

New read-only gate `scripts/ops/managed-coverage.py` (commit d52be22e7fc
on `dispatch/25691205-162755-origin-2026-12-05-jev-relocati`, not pushed):

- For every `expected_services` entry in `docs/ssot/infrastructure/ssot.audit.hosts.yml`
  it resolves the unit name to an owning artifact:
  1. rendered `ssot.jobs.yml` unit (`render_host()` per config.repo host),
  2. file artifact under `ansible/files/<hostdir>/`, `ansible/systemd`,
     `ansible/templates`, `ansible/playbooks/templates`,
     `ansible/roles/*/templates`, or `stacks/<hostdir>/` whose basename /
     `.j2`-stripped / quadlet-stem name is referenced by ansible+stacks yaml,
  3. playbook deploy target — unit name as trailing segment of a
     `dest:`/`path:` value in a play whose `hosts:` pattern resolves via
     inventory groups + `ssot_key_map` to that audit host (covers inline
     `content:` units and src-name != unit-name templates),
  4. escape hatch — `managed: false` or truthy `unmanaged_reason:` on the
     audit entry.
- Host-pattern resolution reuses `scripts/ansible/ssot-inventory-parity.py`'s
  `parse_inventory`/`collect_key_maps` (handles `all:!macos:!disabled`,
  jinja `default()` literals, play-var overrides, `tony-macbook -> macbook`).
- Uncovered entries are **WARN** by default; `--strict` promotes to FAIL.
  `--json` supported. Wired as phase-2 of `scripts/ops/ansible-audit-board.sh`
  (same rc contract as phase-0/1).
- `ssot.ansible-change-procedure.yml` step 9 declare-verify symmetry now
  mentions managed-coverage.
- `tests/test_managed_coverage.py` — 4 tests (no-FAIL on real repo, seed
  cases, warn-not-fail contract, hosts-pattern resolver). All pass.
- Evidence: `docs/ssot/jobs/infrastructure/2026-12-05-managed-coverage-gate.yml`.

## Result

First run on the live tree: **428 ok / 234 warn / 0 fail** across 662
expected_services entries on 8 non-retired hosts. Seed cases verified:
`idc03/jevos.service` OK via `ansible/files/idc03/user-units/jevos.service`
(OPS-1825 already landed the playbook+file in this branch's base);
tony-omen jev units OK via `tony-omen-user-services.yml` +
`ansible/files/tony-omen/{user-units,containers}`; idc02 jev units OK;
con01 `open-jev.service` not yet declared (OPS-1828 pending). The 234-warn
tail is the legitimate unmanaged set (vendor units, hand-installed helpers,
kk-mac LaunchDaemons, transient scopes) — the visibility the card asked for;
owners shrink it via markers or real artifacts.

## How to verify

```
python3 scripts/ops/managed-coverage.py            # 428 ok / 234 warn / 0 fail
python3 scripts/ops/managed-coverage.py --json     # per-entry findings
python3 scripts/ops/managed-coverage.py --strict   # uncovered -> FAIL
python3 -m pytest tests/test_managed_coverage.py   # 4 passed
bash -n scripts/ops/ansible-audit-board.sh
```

## Notes / limits

- Global artifact pools (ansible/systemd, templates, non-host stacks dirs)
  attribute to every audit host — coverage asserts "convergeable", not
  "converged by CI" (e.g. parameterized zram-swap-deploy.yml).
- `playbooks/tasks|vars` fragments carry no `hosts:` and only feed the
  file-artifact token pool.
- Card comms posted to `audit-managed-coverage-verify`.

lessons:
- expected_services names are not all suffix-typed (scopes, launchd labels, bare ids) — candidate-suffix expansion needed.
- unit artifacts live in four roots: ansible/files/<host>, ansible/systemd+templates+roles/templates, and stacks/<host> — litellm-ledger.* deploys from stacks/idc03/litellm.
- quadlets count: foo.container produces foo.service; match the produced name, not the file basename.
- "deployed by a playbook" needs deploy-context evidence — bare names in yaml are mostly secrets-consumers lists and systemd name: args; dest:/path: values and *_unit_files lists are the real signals.
- audit keys != inventory names (tony-macbook -> macbook via ssot_key_map); reuse ssot-inventory-parity.py helpers instead of re-deriving.
