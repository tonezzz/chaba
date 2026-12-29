# Dispatch outcome — conformance-drift-stale-unit-installers-20261221

Card: `conformance-drift-stale-unit-installers-20261221` (OPS-2948)
Host/branch: con01, `dispatch/20261230-054355-conformance-sweep-2026-12-21-c`
Commit: `44a67651d78` — 12 files, +188/-200

## What changed

All three drift verdicts from the 2026-12-21 conformance sweep are fixed
and re-recorded `conformant` via `scripts/ops/conformance-frontier.py
record` (remote `cv|` comms posted to the conformance-frontier card).

1. `ansible/playbooks/idc03-publish-outbox-drain.yml` — deleted every
   unit-file task (inline `chaba-pub-outbox-drain.{timer,service}` copies,
   systemd-analyze verify, daemon-reload, `enable --now`, is-active
   assert). The playbook is now script-copy-only for the sha256-pinned
   `pub-outbox-drain.py` + `pub-outbox-rearm.py` helpers into the idc03
   served checkout; existing `idc03_pub_outbox_approved` + `card_id` gate
   kept. Unit ownership stays with ssot.jobs.yml render +
   jobs-units-converge (rendered manifest already committed under
   `systemd/generated/idc03/`).

2. `ansible/playbooks/install-runner-tools-converge.yml` — reduced to
   gated script-copy-only: new `runner_tools_converge_apply` bool +
   `card_id`/`card_ref` assert (assert excludes check_mode so
   `--check -e apply=true` previews keep working). Unit install,
   unit-hash verify, daemon-reload and the `ignore_errors: true` enable
   task are all gone — that also removes the silent enable-failure mask.
   Script sha256 read-back verify kept, plus an always-on
   in-sync/missing/DRIFT debug line. Stale
   `ansible/systemd/runner-tools-converge.{service,timer}` deleted
   (diverged from all 7 rendered manifests). ssot.jobs.yml notes (x7) and
   ansible/README.md updated to say script-copy-only.

3. `ansible/playbooks/immich-converge.yml` — declare-verify symmetry
   closed: `immich-library.service`, `immich-import.service` and
   `immich-server.service` (parent of the `immich-server.service.d`
   drop-in) added to con01 `expected_services` in
   `ssot.audit.hosts.yml`, verified enabled/active live on con01 today.
   Owning artifacts exist (ansible/files units via this playbook;
   stacks/con01/immich-server quadlet via container-quadlet-converge) —
   `managed-coverage.py` reports no new WARN for them. Playbook now has
   the COPY/ACTIVATE split: unit-file copies stay ungated/inert
   (jobs-units-converge contract), daemon-reload + enable gated on
   `immich_converge_apply` + card_id/card_ref; enable uses
   `systemd_service scope:user enabled:true` instead of
   `command + changed_when: true` (no more always-changed noise).

4. `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` — all
   three playbooks registered in `playbook_registry`.

5. Follow-up card filed for the spec's noted coverage gap:
   `ssot-host-roles-missing-fleet-servers-20261230` (KNB-3702) —
   ssot.host-roles.yml declares no blocks for con01/idc02/idc03/mn01;
   parity check only fails on stale keys so the gap is silent.

## Verification

- `ansible-playbook --syntax-check --check` rc=0 on all three playbooks
  (con01 has ansible-core 2.21.7 + vault password file).
- Live read-only runs from this con01 checkout:
  - `immich-converge.yml --check --diff -c local` rc=0 — ungated copies
    preview only a pre-existing mode drift (installed 0664 vs desired
    0644; a real apply would fix), gated reload/enable skip.
  - `immich-converge.yml --check -e immich_converge_apply=true` — enable
    task reports `ok`/changed=false for already-enabled units
    (idempotent, no false changed).
  - `install-runner-tools-converge.yml --check --diff -c local --limit
    con01` rc=0 — gated tasks skip; report: "con01: converge script
    in-sync" (installed sha256 == worktree).
  - `idc03-publish-outbox-drain.yml --check --diff --limit idc03` rc=0
    over real ssh — pin asserts passed, all mutations skip in check mode.
- `python3 scripts/ansible/ssot-inventory-parity.py` → 47 ok, 0 fail.
- `python3 scripts/ops/managed-coverage.py` → 0 fail; no WARN lines for
  the three new immich entries.
- `yaml.safe_load` OK on all edited YAML.
- Live unit state verified on con01: immich-library/import enabled+active,
  immich-server generated+active, drop-in file present.

spec_coverage:
  - item: "1. idc03-publish-outbox-drain.yml — retire unit-file tasks (keep script install) or delete playbook"
    status: done
    note: "unit tasks deleted; gated pinned script install kept; commit 44a67651d78"
  - item: "2. install-runner-tools-converge.yml — script-copy-only or retire; sync/remove stale ansible/systemd copies; drop ignore_errors on enable; add apply gate"
    status: done
    note: "script-copy-only + runner_tools_converge_apply/card_id gate; ansible/systemd/runner-tools-converge.* deleted; ignore_errors path removed with the enable task"
  - item: "3. immich-converge.yml — expected_services for con01 (or ssot.jobs.yml); fix enable changed_when:true; consider *_approved + card_id gate"
    status: done
    note: "3 units declared in ssot.audit.hosts.yml con01 expected_services (live-verified); enable now systemd_service enabled:true gated on immich_converge_apply + card assert"
  - item: "Note: ssot.host-roles.yml does not declare con01/idc02/idc03/mn01 — separate rubric coverage gap worth a look"
    status: done
    note: "investigated: parity script only fails stale keys; filed KNB-3702 ssot-host-roles-missing-fleet-servers-20261230 with spec + ansible:na + spec_verified stamps"

lessons:
  - "ansible-playbook exists on con01 (~/.local/bin, core 2.21.7) and ~/.config/secrets/ansible-vault-password is present — dispatch-guard allows `--syntax-check --check` and read-only `--check --diff` runs; `-c local --limit <host>` exercises con01-scoped plays without ssh-to-self (which fails: no self key)."
  - "systemd_service scope:user enabled:true (no state) reports changed only on real enablement drift — the idempotent replacement for `command: systemctl --user enable` + `changed_when: true`."
  - "jobs-units-converge COPY/ACTIVATE split is the right template for unit-file converge playbooks: copies into ~/.config/systemd/user are inert/ungated; daemon-reload+enable are the gated activation half."
  - "managed-coverage.py resolves expected_services to owning artifacts via yaml token references — a playbook listing the unit name in a loop var is enough evidence; verified 0 new WARNs for the immich declarations."
  - "ansible copy previews show mode drift the same as content drift — con01's immich units were installed 0664 vs playbook 0644; first real apply will normalize modes (harmless)."
