# Dispatch outcome — conformance-sweep-20261227 (attempt 2)

## What was done
Audited all 5 assigned ansible playbooks against ssot.ansible-change-procedure.yml +
ssot.host-roles.yml + ssot.host-software.yml. All YAML parsed clean
(python3 yaml.safe_load). Verdicts written to docs/reports/conformance/verdicts/
and recorded via `conformance-frontier.py record` (remote `cv|` comms posted to
the standing conformance-frontier card; `verdict_file: null` is the known
pre-write pitfall).

| unit | verdict | headline |
|---|---|---|
| ansible/playbooks/immich-upgrade.yml | conformant | exemplary gated apply: apply+card_id assert, timestamped backup incl. pg_dumpall, ordered restart, API/DB/mount post-verify, no_log on secret-touching task |
| ansible/playbooks/kk-mac-gdrive-backup.yml | conformant | per-play --limit asserts, separate apply flags, declared timer in ssot.audit.hosts.yml; MINOR: no card_id assert, retire play has no pre-delete backup (installer removed same commit — git history is the rollback) |
| ansible/playbooks/memory-prepare.yml | conformant | idempotent converge of declared chaba-render-memory state; no apply gate but safe-converge precedent (fleet-repo-sync); post-asserts outputs + clean report |
| ansible/playbooks/memory-pressure-dig.yml | conformant | fully read-only probes; opt-in controller-side trend file matches ssot.jobs.yml mem-trend job exec exactly |
| ansible/playbooks/memory-verify.yml | conformant | read-only; correct freshness semantics (service exit epoch, not mtime); hard limit read live from ssot.chaba.memory.yml; runs daily in ansible-audit-board |

No drift/debt verdicts -> no follow-up kanban cards required by the contract.
One optional MINOR hardening note (card_id assert + pre-retire backup on
kk-mac-gdrive-backup) is recorded in that verdict's followups.

Prior-attempt note: card comms show the card was repeatedly deferred on
ansible-first/spec_verified gates before ever running — no prior analysis
existed to fix; this run is the first real pass.

spec_coverage:
  - item: "Analyze immich-upgrade.yml vs mapped SSOT, write verdict JSON, record via conformance-frontier.py"
    status: done
    note: "verdicts/ansible-playbooks-immich-upgrade-yml.json; record posted (cv| comm)"
  - item: "Analyze kk-mac-gdrive-backup.yml vs mapped SSOT, write verdict JSON, record"
    status: done
    note: "verdicts/ansible-playbooks-kk-mac-gdrive-backup-yml.json; record posted"
  - item: "Analyze memory-prepare.yml vs mapped SSOT, write verdict JSON, record"
    status: done
    note: "verdicts/ansible-playbooks-memory-prepare-yml.json; record posted"
  - item: "Analyze memory-pressure-dig.yml vs mapped SSOT, write verdict JSON, record"
    status: done
    note: "verdicts/ansible-playbooks-memory-pressure-dig-yml.json; record posted"
  - item: "Analyze memory-verify.yml vs mapped SSOT, write verdict JSON, record"
    status: done
    note: "verdicts/ansible-playbooks-memory-verify-yml.json; record posted"
  - item: "drift/debt verdicts file kanban cards"
    status: done
    note: "n/a — all 5 verdicts conformant; no drift/debt findings requiring cards"

lessons:
  - "conformance-frontier.py record emits verdict_file:null when the verdict JSON is pre-written — expected; verify via the posted cv| comm / frontier.json, not the return field."
  - "Missing card_id enforcement on gated applies is an accepted MINOR in this corpus (kk-external-backup precedent) — verdict stays conformant; only undeclared-state or unconditional-mutation gaps escalate to drift/debt."
  - "Safe-idempotent converges without an apply gate (fleet-repo-sync, memory-prepare) are conformant-with-note, not drift — the PPAV 'read-only by default' posture yields to 'the converge IS the purpose' when mutation is declared-state-only and check_mode-aware."
  - "kk-mac-gdrive-backup's retire play deletes units whose installer playbook was removed in the same commit — rollback rests on git history + job SSOT docs; worth a backup step if a third backup playbook retires something."
