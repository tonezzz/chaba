# Dispatch outcome — conformance-netdata-mn01-gated-apply-gaps

Card: `conformance-netdata-mn01-gated-apply-gaps` (AUD-3621 follow-up batch)
Host/branch: tony-omen, `dispatch/20261229-181953-fix-gated-apply-conformance-on`
Commit: `368e388da39` — 7 files, +104/-44

## What changed

All three playbooks now carry the gated-apply + card-traceability pattern
(`*_apply` bool default false + `card_id is defined or card_ref is defined`
assert gated on `apply AND not ansible_check_mode`, matching the
idc03-gmail-netdata-hygiene.yml / idc03-memory-guard.yml precedent):

1. `ansible/playbooks/netdata-alarm-tuning.yml` — added
   `netdata_alarm_tuning_apply: false`; new "Require card traceability"
   assert; `when` on the health.d dir-create and file-copy tasks now
   requires the apply var; the `Reload Netdata health configuration`
   handler carries the same `when`. Usage header documents the gated
   apply command.
2. `ansible/playbooks/netdata-streaming.yml` — added
   `netdata_streaming_apply: false`; same card-traceability assert; the
   `lineinfile` task now requires `[stream.conf exists, apply]`; the
   `Restart netdata` (netdata.service restart) handler is gated on the
   apply var. Stat/debug report tasks stay ungated — read-only preview
   preserved.
3. `ansible/playbooks/mn01-base.yml` — added the card-traceability assert
   alongside the existing `mn01_base_apply` + `--limit` scope assert;
   usage header updated.
4. `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` — all
   three playbooks registered in `playbook_registry`.
5. Verdict files for all three units updated to `conformant` and
   re-recorded via `scripts/ops/conformance-frontier.py record` (status
   `scanned`, remote `cv|` comms posted to the conformance-frontier card).

## Verification

- `ansible-playbook --syntax-check --check` rc=0 on all three playbooks
  (run on tony-omen with `ANSIBLE_VAULT_PASSWORD_FILE` pointed at a dummy
  file — this host has no `~/.config/secrets/ansible-vault-password`; the
  cfg comment documents the override for non-controller runs).
- `yaml.safe_load` OK on the edited SSOT file; all three registry keys
  present.
- Assert `when` excludes `ansible_check_mode`, so the daily
  converge-check `--check -e <apply_var>=true` pattern (no card_id)
  keeps reporting drift instead of failing — the KNOWN_PITFALLS trap.
- No live ansible runs against hosts were performed (dispatch guard +
  no vault password on this host); changes are repo-only.

spec_coverage:
  - item: "netdata-alarm-tuning.yml — add netdata_alarm_tuning_apply bool + card_id/card_ref assert; gate file/dir-copy tasks and handler notify; keep check/diff report path working"
    status: done
    note: "apply var + assert added; both mutating tasks and reload-health handler gated; stat-free play still reports under --check -e apply=true"
  - item: "netdata-streaming.yml — add netdata_streaming_apply bool + card_id/card_ref assert; gate lineinfile + handler"
    status: done
    note: "lineinfile when=[stat.exists, apply]; Restart netdata handler gated on apply; assert excludes check mode"
  - item: "mn01-base.yml — add card_id/card_ref assert when mn01_base_apply"
    status: done
    note: "new assert task after scope guard, when=[mn01_base_apply, not ansible_check_mode]"
  - item: "register all three in playbook_registry"
    status: done
    note: "three entries added to ssot.ansible-change-procedure.yml playbook_registry"
  - item: "syntax-check clean"
    status: done
    note: "ansible-playbook --syntax-check --check rc=0 x3 on tony-omen"
  - item: "re-run conformance-frontier record to flip verdicts"
    status: done
    note: "record x3 -> verdict conformant, status scanned, remote posted"

lessons:
  - "card_id/card_ref asserts for gated applies must carry `not ansible_check_mode` in `when` — converge-check runs `--check -e <apply_var>=true` with no card_id and would fail daily otherwise."
  - "Handlers can carry `when:` — gating the notifying task alone is sufficient, but an explicit handler `when: <apply>` is cheap defense-in-depth."
  - "On hosts without ~/.config/secrets/ansible-vault-password, ansible-playbook fails at config load even for --syntax-check; ANSIBLE_VAULT_PASSWORD_FILE=<dummy> unblocks read-only checks (vault vars decrypt lazily)."
  - "conformance-frontier.py record posts a `cv|unit|verdict|ref` comm to the standing card automatically — no manual board-api call needed to flip a verdict."
