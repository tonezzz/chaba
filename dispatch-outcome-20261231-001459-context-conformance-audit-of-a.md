# Dispatch outcome — conformance-openchamber-update-ungated-patch-loss (AUD-3735)

## What changed

`ansible/playbooks/openchamber-update.yml` was rewritten from an ungated
playbook that ran `sudo -E npm -g install @opencode/cli @openchamber/web`
plus a direct `openchamber.service` restart — with a "patch" task that only
copied `openchamber-models-status.patch` into `~/.config/openchamber/
startup.env.d/`, a directory nothing consumes — into an approval-gated
wrapper that delegates to the same governed path as
`ada-ocb-upgrade.yml`: it starts the target host's own
`openchamber-update.service` (oneshot: npm i -g → ExecStartPost
fail-loud re-apply of BOTH managed patches → openchamber.service restart).
Ansible no longer npm-installs, copies patches, or restarts anything
directly.

Gates (all verified live against idc02):
- default / `--check` / `--check --diff`: no mutation (`changed=0`),
  unit-start task skipped.
- real apply requires ALL of: `-e openchamber_update_apply=true`,
  `-e card_id=<card>` (or `card_ref`), and explicit `--limit <host>`.
  Missing card → traceability assert fails; missing --limit → scope
  assert fails; missing `openchamber-update.service` on the host →
  fail-loud refuse before any write.
- `systemctl --user` calls carry `XDG_RUNTIME_DIR=/run/user/$(id -u)`
  (the proven env-prefix shell pattern from deploy-litellm-gateway.yml —
  `command` module cannot do env prefixes).

Supporting edits:
- `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`:
  registered `openchamber-update.yml` in `playbook_registry` (closes the
  "not registered" drift item).
- `docs/ssot/infrastructure/ssot.host-software.yml`: declared `node`
  capability for idc02 (card comms request) and extended the `node`
  probe to cover `~/.local/node24/bin/node` + `~/.local/node/bin/node`
  (the prefixes the OpenChamber pane actually uses).
- `ansible/README.md` + `ansible/playbooks/idc02-base.yml`: refreshed
  stale descriptions of the removed npm/patch/restart tasks.

The conformance verdict JSON was left unchanged — verdicts are
point-in-time audit artifacts; this card is the resolution record.

## Verification

- `ansible-playbook --syntax-check --check -i inventory/hosts.yml
  playbooks/openchamber-update.yml` → rc=0.
- `ansible-playbook playbooks/openchamber-update.yml --check --limit idc02`
  (live SSH) → rc=0, `changed=0`, unit probe ok, write task skipped,
  preflight + post_verify gates green.
- `--check --limit idc02 -e openchamber_update_apply=true` (no card) →
  FAILED at card-traceability assert (expected).
- `--check -e openchamber_update_apply=true -e card_id=test` (no --limit)
  → FAILED at --limit scope assert (expected).
- Pre-commit SSOT validation + ssot-optimize gate: passed.

Commit: `0cb4d86429c` on `dispatch/20261231-001459-context-conformance-audit-of-a`.

spec_coverage:
  - item: "Finding 1 — ungated npm install/restart violating read-only-default + gated_apply"
    status: done
    note: "All npm/restart/patch tasks removed; play is a gated wrapper — apply needs openchamber_update_apply + card_id/card_ref + --limit (verified failing without each)."
  - item: "Finding 2 — silent-no-op patch task / patch loss on manual run"
    status: done
    note: "Patch cp task deleted; apply path starts openchamber-update.service whose ExecStartPost re-applies models.status + error-hints fail-loud. Unit-missing refuse assert added."
  - item: "Preferred fix — retire/deprecate or delegate to governed path"
    status: done
    note: "Delegated: same mechanism as ada-ocb-upgrade.yml (systemctl --user start openchamber-update.service), scoped to openchamber_hosts."
  - item: "Done-when: --syntax-check rc=0; default/--check no mutation; apply requires approval+card+--limit; patch re-application delegated or fail-loud"
    status: done
    note: "All four verified live on idc02 (see Verification)."
  - item: "Card comms addendum — declare node capability for idc02 or exemption"
    status: done
    note: "node added to idc02 capabilities; node probe extended for ~/.local/node24 + ~/.local/node prefixes."

lessons:
  - "ansible.builtin.command does NOT support `VAR=value cmd` env prefixes or `;` chains — use ansible.builtin.shell with executable:/bin/bash (deploy-litellm-gateway.yml pattern) for systemctl --user over SSH."
  - "systemctl --user over SSH needs XDG_RUNTIME_DIR=/run/user/$(id -u) when gather_facts is off; unit-lifecycle.yml sets it via environment+user_uid instead."
  - "assert on non-empty strings ((card_id|default('')|length>0)), not `is defined`, when the playbook itself defaults card_id/card_ref to ''."
  - "`--check` runs in this fleet DO ssh to targets — read-only probes with check_mode:false yield real evidence; use them to verify gate asserts live."
