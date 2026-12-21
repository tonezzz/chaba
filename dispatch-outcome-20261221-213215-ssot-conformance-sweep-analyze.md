# Dispatch outcome — conformance-sweep-20261221 (SSOT-CONFORMANCE SWEEP)

Audited 5 ansible playbooks against ssot.ansible-change-procedure.yml +
ssot.host-roles.yml + ssot.host-software.yml. Verdict JSONs committed under
docs/reports/conformance/verdicts/ and recorded via
scripts/ops/conformance-frontier.py (cv| comms posted to the
conformance-frontier card; local frontier converged via `sync`).

## Verdicts

| unit | verdict | headline |
|---|---|---|
| ansible/playbooks/idc03-publish-outbox-drain.yml | drift | writes inline chaba-pub-outbox-drain units that diverge from the ssot.jobs.yml rendered manifest (OnBootSec 2min vs 1min, no job-emit ExecStopPost) — re-run regresses the rendered unit |
| ansible/playbooks/immich-converge.yml | drift | immich-library/immich-import units + drop-in declared nowhere (not ssot.jobs.yml, not audit.hosts expected_services) — invisible to drift audits; enable task changed_when:true always reports changed; no apply/card gate |
| ansible/playbooks/install-runner-tools-converge.yml | drift | ansible/systemd/runner-tools-converge.* stale vs all 7 rendered manifests (missing RandomizedDelaySec, job-emit ExecStopPost, TimeoutStartSec); ssot.jobs.yml says unit ownership moved to render path; ignore_errors:true on enable |
| ansible/playbooks/jevos-service.yml | conformant | owning playbook for a formerly live-only unit; scope+apply guards, never-restart contract, declared in audit.hosts. Minor: apply doesn't assert card_id |
| ansible/playbooks/jobs-units-converge.yml | conformant | reference implementation of the COPY/ACTIVATE contract; committed-manifest source, batched probes, opt-in marker-gated prune |

## Drift card filed

OPS-2948 `conformance-drift-stale-unit-installers-20261221` (backlog) —
covers all three drift findings + notes the ssot.host-roles.yml coverage
gap (con01/idc02/idc03/mn01 undeclared).

## Verification

- yaml.safe_load parse: all 5 playbooks OK
- sha256 pins in idc03-publish-outbox-drain verified against repo scripts (match)
- diffs run: playbook-embedded/ansible systemd unit sources vs
  systemd/generated/<host>/ rendered manifests (all 7 hosts diverge for
  runner-tools-converge; idc03 pub-outbox-drain diverges)
- greps: immich units absent from ssot.jobs.yml + ssot.audit.hosts.yml;
  jevos.service present in audit.hosts expected_services
- frontier record confirmed: all 5 units show status/verdict in
  reports/conformance/frontier.json after sync

spec_coverage:
  - item: "For EACH unit: read code/files in worktree"
    status: done
    note: all 5 playbooks read in full; referenced unit sources under ansible/files + ansible/systemd + systemd/generated also inspected
  - item: "Load mapped SSOT rubric files (ansible-change-procedure, host-roles, host-software)"
    status: done
    note: all three rubric files read; cross-checked ssot.jobs.yml + ssot.audit.hosts.yml + inventory as declare-verify evidence
  - item: "VERIFY where applicable (compile/lint/tests/ssot-validate)"
    status: done
    note: yaml.safe_load on all 5 playbooks; sha256 pin verification; unit-content diffs vs rendered manifests; no ssot.*.yml units in scope so ssot-validate n/a
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py record"
    status: done
    note: 5 verdict files committed (94015e1); record posted cv| comms + frontier entries verified post-sync
  - item: "drift/debt verdicts MUST file a kanban card via POST /card"
    status: done
    note: OPS-2948 filed covering all three drift units
  - item: "Budget ~15 min/unit, max the units listed"
    status: done
    note: exactly the 5 listed units audited; no extras

lessons:
  - "Stale ansible/systemd/*.service|timer copies are a recurring drift class: once a job lands in ssot.jobs.yml, render-jobs.py + jobs-units-converge own the unit and any hand-copied installer becomes a regression vector — audit playbooks that copy unit files against systemd/generated/<host>/ before trusting them."
  - "conformance-frontier.py record does not persist locally when sync() already applied the same verdict from remote cv| comms (changed:false -> no save_frontier); run `sync` afterwards if you want the worktree frontier.json populated."
  - "immich-library/immich-import on con01 are installed by ansible but declared in no SSOT — declare-verify symmetry gaps hide whole unit families from audit-fleet-services; grep expected_services when a playbook installs units."
