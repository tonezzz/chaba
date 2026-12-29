# Dispatch outcome — macbook-stay-on-ssot-declaration-gap (KNB-3249)

Card: `macbook-stay-on-ssot-declaration-gap`
Branch: `dispatch/20261229-165930-conformance-verdict-docs-repor` — 1 commit (`c51649f6709`), not pushed.

## Decision: option (a) — register as converge + declare

The playbook codifies the verified 2026-11-27 stay-on bundle
(`infra/macbook-stay-on-2026-11-27.md`) — persistent expected state on a
dispatch-runner host. Drift (gsettings reset, logind drop-in revert, HA
charge-band automation re-enabled) would silently remove fleet capacity,
so it earned a daily drift check rather than a historical marker.

## What changed

- `ansible/playbooks/macbook-stay-on.yml`
  - Play-level `environment:` pins `XDG_RUNTIME_DIR`/`DBUS_SESSION_BUS_ADDRESS`
    so gsettings/dconf reach tony's session bus over BatchMode SSH
    (host-login-screen.yml pattern — without this the probes can fail
    with no session).
  - New assert: `card_id`/`card_ref` required when
    `macbook_stay_on_apply` — gated on `not ansible_check_mode` because
    converge-check passes `apply=true` under `--check` without a card id.
  - uri POST + privileged logind `copy` (become) gated on
    `not ansible_check_mode` — check runs have no `-K`; drift is already
    reported by the probe tasks.
  - HA token + GET legs: `failed_when:false` + `ignore_unreachable` +
    `when`-guard on token stdout — omen/HA absence degrades the leg to
    `unverified` (never drift, never apply) instead of a daily error.
  - GNOME probe: `failed_when:false`, drift computed only from verified
    non-empty values (missing session bus -> unverified, not drift).
  - Emits `DRIFT-AUDIT playbook=macbook-stay-on.yml host=<h>
    drift=yes|no detail=gnome|logind|ha` for converge-check's verdict path.
  - Header documents the converge-check pair + `-e card_id=<id>` apply.
- `scripts/ops/converge-check.py`
  - `CONVERGES` row: `(playbooks/macbook-stay-on.yml, tony-macbook,
    macbook_stay_on_apply)`.
  - `DIGEST_ONLY_PLAYBOOKS` entry — apply notify-restarts
    systemd-logind, POSTs to tony-ha, writes dconf; nothing whitelisted
    or safe for unattended apply. Repair stays manual via ansible-run.sh.
- `docs/ssot/infrastructure/ssot.home-assistant.automations.yml`
  - New entry `mac_plug_charge_band_80_60` (group editable, desired
    state OFF, parked 2026-11-27, drift-checked daily).
- `docs/ssot/ssot.mysystem.macbook.yml`
  - Power & Sleep was stale ("hibernate fix pending sudo" though applied
    2026-11-27): Lid-close suspend now documents `HandleLidSwitch=suspend`,
    hibernate-resume item -> done, new "GNOME idle sleep disabled" item.
- `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`
  - `playbook_registry` entry for macbook-stay-on.yml.
- `docs/reports/conformance/verdicts/ansible-playbooks-macbook-stay-on-yml.json`
  - verdict `debt` -> `conformant`; findings marked RESOLVED; re-recorded
    via `conformance-frontier.py record` (`remote: posted`, cv| comm on
    the `conformance-frontier` card).
- `docs/ssot/jobs/infrastructure/2026-12-29-macbook-stay-on-converge-registration.yml`
  - Job trail: decision, steps, verification, rollback, lessons.

## Verification

- `yaml.safe_load` clean: playbook + all 4 edited/created YAML files;
  verdict JSON parses.
- `python3 -m py_compile scripts/ops/converge-check.py` clean.
- `ansible-playbook --syntax-check` rc=0 via payload script on a temp
  copy with `community.general.dconf` -> `ansible.builtin.debug` — the
  real file fails module resolution only because the community.general
  collection is not installed on con01 and galaxy.ansible.com returned
  503 (environmental; collection is declared in ansible/requirements.yml
  and present on controllers). Live `--check` deferred to the next
  converge-check run — remote hosts unreachable from the worktree.
- `conformance-frontier.py record ... --verdict conformant` ->
  `remote: posted`.

## How to verify

- `git show c51649f6709 --stat` — 7 files.
- Next `ansible-converge-check` run (tony-dell, ~07:17) should include
  `playbooks/macbook-stay-on.yml x tony-macbook` in its pairs; a clean
  run emits `DRIFT-AUDIT ... drift=no` (or `unverified` legs noted in
  detail when omen/session bus is absent).
- Manual apply path:
  `ansible-run.sh playbooks/macbook-stay-on.yml --limit tony-macbook -e macbook_stay_on_apply=true -e card_id=<id>`.

spec_coverage:
  - item: "(a) register the playbook as a periodic converge (ssot.jobs.yml entry or converge-check row)"
    status: done
    note: "converge-check CONVERGES row + DIGEST_ONLY_PLAYBOOKS entry in scripts/ops/converge-check.py:118-132,513-557 — daily --check --diff digest pair"
  - item: "declare the three managed items in the appropriate SSOT files"
    status: done
    note: "GNOME sleep-inactive-{battery,ac}-type='nothing' + logind HandleLidSwitch=suspend -> ssot.mysystem.macbook.yml Power & Sleep; HA automation.mac_plug_charge_band_80_60 (desired off) -> ssot.home-assistant.automations.yml:191-203"
  - item: "or (b) mark historical — not taken; option (a) chosen and completed"
    status: done
    note: "n/a — mutually exclusive alternative; (a) implemented instead"
  - item: "add -e card_id assert if kept live"
    status: done
    note: "assert requires card_id|card_ref on real applies (apply and not ansible_check_mode) — playbook lines ~68-78; canonical card_id name is ansible-ledger visible"
  - item: "conformance verdict resolution"
    status: done
    note: "verdict JSON flipped debt->conformant, all drift_or_risk items marked RESOLVED/residual, re-recorded via conformance-frontier.py (remote: posted)"

lessons:
  - "converge-check passes the pair's apply var=true under --check --diff: any `when: <apply>` assert or become/uri task must also exclude ansible_check_mode, or the daily run fails (or worse, mutates) exactly when it should only preview."
  - "Delegated probes (delegate_to another host) need failed_when:false + ignore_unreachable + a when-guard on registered stdout, or one sleeping desktop turns a daily digest into daily errors — degrade the leg to 'unverified' instead."
  - "gsettings/dconf over ansible BatchMode SSH needs play-level XDG_RUNTIME_DIR/DBUS_SESSION_BUS_ADDRESS pins (host-login-screen.yml precedent) — SSH sessions have no session bus."
  - "community.general isn't installed on con01 and galaxy.ansible.com 503'd — verify playbook syntax on a temp copy with the module name stubbed; the collection resolves on real controllers via ansible/requirements.yml."
