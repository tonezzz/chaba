# Dispatch outcome — conformance-gmail-netdata-hygiene-apply-gate

Card: `conformance-gmail-netdata-hygiene-apply-gate` (ref AUD-2886)
Branch: `dispatch/20261220-220026-fix-ansible-playbooks-idc03-gm`
Commit: `2e7a959ac4b`

## What changed

`ansible/playbooks/idc03-gmail-netdata-hygiene.yml` — option (b) from the
card spec, the smaller honest fix:

1. **Added card-traceability assert** — new task "Require card traceability
   for a gated apply run" requires `card_id is defined or card_ref is
   defined` whenever `gmail_hygiene_apply=true` on a real run
   (`when: gmail_hygiene_apply | bool` + `not ansible_check_mode`,
   `tags: [always]`). Same shape as `idc03-memory-guard.yml`; check-mode
   plan previews stay exempt.
2. **Kept copies ungated** — script/unit copies + conditional
   daemon-reload remain the ungated idempotent converge
   (deploy-mcp-scripts.yml precedent: the copy IS the converge). Only the
   `systemctl --user enable` stays behind `gmail_hygiene_apply`.
3. **Corrected the header** — no longer claims "Converge needs
   `-e gmail_hygiene_apply=true`". It now states a `--check` run is the
   read-only report, a plain run converges the files, and only the timer
   enable is gated + traceable.

`docs/reports/conformance/verdicts/ansible-playbooks-idc03-gmail-netdata-hygiene-yml.json`
— verdict updated `drift` → `conformant` with resolved-item notes and new
evidence.

## Verification

- `ansible-playbook --syntax-check` — clean (ansible-core 2.21.6).
- `--check --diff --limit idc03` run **from tony-dell** against the
  worktree bytes (staged to `/tmp/gmail-hygiene-check`, removed after):
  0 unreachable / 0 failed / changed=2. Diff shows **real live mode
  drift**: installed script `0775` vs canonical `0755`, both units `0664`
  vs `0644` — content byte-identical. Timer `enabled / active`,
  service last run `success 0`.
- Gate proof: `ansible-playbook --limit idc03 -e gmail_hygiene_apply=true`
  (no card_id) **fails at the new assert before any mutation**
  (changed=0) — verified from both idc02 and tony-dell.
- `--check -e gmail_hygiene_apply=true` without card_id passes — plan
  previews correctly exempt.
- `ansible-lint` on the playbook: 0 failures, 4 pre-existing warnings
  (systemctl-via-command + shell pipe on untouched report tasks).

## Notes / follow-ups

- The live mode drift (0775/0664 → 0755/0644) is host state, not playbook
  drift — a plain ungated playbook run converges it. The playbook is not
  in converge-check CONVERGES, so it waits for the next deliberate run;
  low risk (tony-owned hourly hygiene script, group-write/other-exec bits
  only). Not applied here — dispatch scope was fix + verify, not deploy.
- Apply var kept as `gmail_hygiene_apply` (card spec names it; fleet-wide
  `*_apply` convention already exists alongside `*_approved`).

spec_coverage:
  - item: "add an assert requiring card_id or card_ref when gmail_hygiene_apply is true (same pattern as idc03-memory-guard.yml)"
    status: done
    note: "new assert task added; verified failing closed without card_id on tony-dell + idc02, exempt in --check"
  - item: "either (a) gate copy/daemon-reload behind gmail_hygiene_apply, or (b) keep copies ungated + correct header"
    status: done
    note: "chose (b): copies stay ungated (deploy-mcp-scripts precedent), header rewritten to state the real contract"
  - item: "Verify: ansible-playbook --syntax-check; read-only --check --limit idc03 run from tony-dell"
    status: done
    note: "syntax-check clean; --check --diff --limit idc03 executed from tony-dell via staged /tmp copy of worktree bytes (uncommitted change invisible to tony-dell checkout), 0 unreachable/0 failed"
  - item: "Verdict file: docs/reports/conformance/verdicts/ansible-playbooks-idc03-gmail-netdata-hygiene-yml.json"
    status: done
    note: "updated drift -> conformant with evidence; live mode drift recorded as host-state observation"

lessons:
  - "Gated-apply asserts should be `when: <apply_var> and not ansible_check_mode` + `tags: [always]` — plan previews (--check with apply vars) must not demand card_id, but real gated runs must fail before any mutation."
  - "For conformance fixes on uncommitted worktree bytes, 'run from tony-dell' still works: rsync playbook + files/idc03 + inventory + ansible.cfg to /tmp on the controller and run there — playbook_dir-relative paths resolve identically."
  - "copy-mode drift (0775/0664 vs declared 0755/0644) is invisible to byte-compare captures — the 2026-12-19 'byte-identical' header note was true for content but the live modes had already drifted; --check --diff is what catches it."
