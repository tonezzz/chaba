# Dispatch outcome — converge-ocb-services.yml missing template

Card: conformance-converge-ocb-services-yml-br-306a05
Branch: dispatch/25691210-100219-ansible-playbooks-converge-ocb
Commit: d637e64943c

## What changed

Restored the missing template rather than retiring the playbook — the
playbook is advertised in `ssot.ansible-change-procedure.yml`
playbook_registry and referenced as the enablement/state owner by the
*-base.yml playbooks, so the door was worth keeping.

- `ansible/playbooks/templates/ocb-converge.sh.j2` (new, ~240 lines):
  renders a per-host bash script that embeds the host's
  `expected_services`/`expected_absent` (from
  `ssot.audit.hosts.yml` via the shared ssot-host-context loader) as JSON
  and converges them with python3 + systemctl.
  - APPLY=0 (playbook default): audit-only, prints
    `OK/FIXED/DRIFT/FAIL <unit>` per entry plus a summary line.
  - APPLY=1 (`-e apply=true`): enforces — `enable --now` for
    declared-active service/socket/timer, `stop`+`disable` for
    declared-inactive/absent, `unmask` for masked oneshots.
  - Mirrors `scripts/audit-hosts.py` `diff_against_ssot` semantics:
    oneshot+active contract is "unit file exists and isn't masked"
    (oneshots legitimately sit inactive); transient `app-*.scope` units
    are never auto-started (reported DRIFT when absent, stopped when
    declared non-running); enablement is checked here per the
    mn01-base.yml contract ("that one owns the enabled-state check").
  - Scope handling: `user` → `systemctl --user`; `system` → plain
    `systemctl` for read probes (works unprivileged) and `sudo -n` for
    mutations since the play runs `become: false` — hosts without
    passwordless sudo report FAIL on system-scope fixes, honestly.
- `ansible/playbooks/converge-ocb-services.yml`: render + run tasks get
  `check_mode: false` and APPLY is forced to `0` when
  `ansible_check_mode` — so `--check` now exercises the real audit path
  (previously it skipped the run entirely, and before the fix it died at
  the template task).

## Verification

- `ansible-playbook -i inventory/hosts.yml playbooks/converge-ocb-services.yml --check --limit tony-dell`
  → ok=33 changed=1 failed=0; converge script rendered to
  `~/.local/bin/ocb-converge.sh` on tony-dell and ran audit-only:
  `OK=196 FIXED=0 DRIFT=13 FAIL=0` in ~3s.
- The 13 DRIFT lines are genuine declared-vs-live gaps on tony-dell
  (e.g. merge-sweep.timer / cast-ha-panel.timer / ollama-tailnet-fwd.*
  declared absent but running; 4 timers with missing unit files;
  gdm.service running-but-disabled). They are the tool working, not
  bugs — reconcile via SSOT or `-e apply=true`.
- Template rendered standalone via `ansible -m template` for tony-dell's
  SSOT block: `bash -n` clean, embedded python compiles, JSON parses
  (113 expected_services entries).

## Notes / follow-ups

- First --check run deployed the rendered script to tony-dell's
  `~/.local/bin/ocb-converge.sh` (intended path; content identical to
  what a real run produces).
- System-scope *fixes* need passwordless sudo or a become-enabled play;
  audit/probe coverage works everywhere. If fleet apply is wanted for
  system units, that's a separate decision (sudoers or become split).
- The drift items above may deserve their own triage card if not
  already covered by audit-auto cards.

lessons:
- ansible `template` + `shell` render-then-run playbooks need
  `check_mode: false` on both tasks (and APPLY forced 0 under check) or
  `--check` silently skips the payload it exists to verify.
- `systemctl` read verbs (list-units/is-active/is-enabled) work
  unprivileged at system scope; only mutations need root — probe with
  plain `systemctl`, mutate via `sudo -n`, and `sudo -n` fails fast
  where no NOPASSWD rule exists (don't use it for probes).
- Cache `systemctl list-units`/`list-unit-files` per scope in converge
  scripts — per-entry probing made a 300-entry host take minutes.
