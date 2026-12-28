# Dispatch outcome — conformance-sweep-20261226 (attempt 2)

SSOT-conformance sweep over 5 ansible playbooks vs
`ssot.ansible-change-procedure.yml` + `ssot.host-roles.yml` +
`ssot.host-software.yml`. Attempt 1 never executed — every runner
deferred (ansible-first gate + host overload); this run did the full
contract on tony-dell.

## Verdicts (all recorded via conformance-frontier.py, cv| comms posted)

| unit | verdict | verdict file |
|---|---|---|
| ansible/playbooks/immich-upgrade.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-immich-upgrade-yml.json |
| ansible/playbooks/kk-mac-gdrive-backup.yml | **drift** | docs/reports/conformance/verdicts/ansible-playbooks-kk-mac-gdrive-backup-yml.json |
| ansible/playbooks/memory-prepare.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-memory-prepare-yml.json |
| ansible/playbooks/memory-pressure-dig.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-memory-pressure-dig-yml.json |
| ansible/playbooks/memory-verify.yml | conformant | docs/reports/conformance/verdicts/ansible-playbooks-memory-verify-yml.json |

## Drift finding (filed as OPS-3526, queued)

`kk-mac-gdrive-backup.yml`:
1. Gated apply (`kk_external_retire_apply`/`kk_mac_backup_apply`) has **no
   card_id/card_ref assert** — violates
   `var_contract.gated_apply` + `prep_plan_apply_verify.required_vars`
   (OPS-1424 decision 3A).
2. Play 3 installs `kk-mac-gdrive-backup.{service,timer}` on tony-dell via
   inline `copy content:` — no ssot.jobs.yml job, no ansible/files unit —
   so `timer-catalog-audit.py` reports it UNKNOWN (already listed in
   focus-inbox/2026-12-27-081434-timer-catalog-audit.yml). Fix options in
   the card; ansible/files codification preferred.

## Notes on the conformant four

- immich-upgrade: textbook gated-apply (apply flag + card_id assert,
  backup, ordered restart, consumer-proof verify, no_log on secret
  leg); job SSOT already filed.
- memory-prepare: ungated but idempotent converge (deploy-mcp-scripts
  precedent) — only repairs the already-job-rendered render timer +
  runs the system's own render.
- memory-pressure-dig: read-only probes (procedure `excludes`), real
  consumer = mem-trend-tony-dell hourly job.
- memory-verify: read-only asserts, SSOT-driven hard limit, correct
  --if-stale freshness semantics, wired into daily ansible-audit-board.

## Verification

- `yaml.safe_load` clean on all 5 playbooks.
- `conformance-frontier.py record` returned `changed:true,
  remote:posted` for all 5 (`verdict_file:null` is the known
  pre-written-verdict pitfall; frontier status + cv| comms are the
  record — verified in output above).
- Drift card OPS-3526 created via board-api with `ansible:` +
  `spec_verified` stamped.

spec_coverage:
  - item: "For EACH unit: read code, load mapped SSOT rubrics, VERIFY, write verdict JSON + record via conformance-frontier.py"
    status: done
    note: "5/5 units audited, verdicts committed under docs/reports/conformance/verdicts/, frontier record posted for each"
  - item: "drift/debt verdicts MUST file a kanban card via board-api"
    status: done
    note: "1 drift verdict -> OPS-3526 (queued, ansible+spec_verified stamped); 0 debt"
  - item: "Reusable knowledge -> POST /lesson or MDDB chaba-lessons"
    status: done
    note: "no new reusable lesson beyond known pitfalls already harvested (verdict_file:null, gated-apply pattern)"

lessons:
  - "timer-catalog-audit.py only credits ssot.jobs.yml + ansible/files + SCRIPT_INSTALLED/ANSIBLE_MANAGED — playbooks that write units via inline copy content: are invisible to it; prefer ansible/files codification for new units."
  - "conformance-sweep cards can sit queued for days on runner defers (ansible-first gate + overload); attempt N may find zero prior work done — always re-audit from scratch."
